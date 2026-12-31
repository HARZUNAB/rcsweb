"""Correlación de formas de onda para estaciones sin arribos.

Este módulo corre en el servicio auxiliar ``disponibilidad``, que es el único
con acceso al SDS y al recordstream. Usa ObsPy para leer y preparar las trazas,
y NumPy para las métricas de STA/LTA y correlación cruzada.

La idea es comparar una estación de referencia, que sí tiene un pick P, con
estaciones que estaban disponibles pero no fueron picadas. El resultado es un
indicio para revisión, no un pick automático.
"""

from __future__ import annotations

import io
import math
import subprocess
import threading
import time
from collections import OrderedDict
from datetime import UTC, datetime

import numpy as np
from scipy import signal as scipy_signal

VERSION = 6

ESTADO_CON_DATOS = "CON_DATOS"
ESTADO_SIN_DATOS = "SIN_DATOS"
ESTADO_DATOS_INSUFICIENTES = "DATOS_INSUFICIENTES"

CLASIFICACION_PODRIA = "podria_picarse"
CLASIFICACION_SENAL = "senal_detectada"
CLASIFICACION_DEBIL = "senal_debil"
CLASIFICACION_SIN_SENAL = "sin_senal"
CLASIFICACION_SIN_DATOS = "sin_datos"

ETIQUETAS = {
    CLASIFICACION_PODRIA: "Podría haberse picado",
    CLASIFICACION_SENAL: "Señal detectada (revisar)",
    CLASIFICACION_DEBIL: "Señal débil",
    CLASIFICACION_SIN_SENAL: "Sin señal clara",
    CLASIFICACION_SIN_DATOS: "Sin datos",
}

MAX_CANDIDATOS = 500
MAX_VENTANA_S = 600.0
MIN_MUESTRAS = 50
VENTANA_RUIDO_S = 8.0
VENTANA_EVENTO_ANTES_S = 0.5
VENTANA_EVENTO_DESPUES_S = 3.0
NPERSEG_ESPECTRAL = 256


class ErrorCorrelacion(ValueError):
    """Solicitud de correlación inválida."""


def _texto(valor) -> str:
    return str(valor if valor is not None else "").strip()


def _numero(valor, defecto=None):
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return defecto
    if not math.isfinite(numero):
        return defecto
    return numero


def parse_stream(stream: str) -> tuple[str, str, str, str]:
    """Separa NET.STA.LOC.CHA y tolera localización vacía."""
    partes = _texto(stream).split(".")
    if len(partes) != 4 or not partes[0] or not partes[1] or not partes[3]:
        raise ErrorCorrelacion(f"Stream inválido: {stream!r}")
    return partes[0], partes[1], partes[2], partes[3]


def _instante(valor: str, campo: str) -> float:
    limpio = _texto(valor).replace("Z", "+00:00")
    if not limpio:
        raise ErrorCorrelacion(f"Falta {campo}.")
    try:
        instante = datetime.fromisoformat(limpio)
    except ValueError as exc:
        raise ErrorCorrelacion(f"{campo} no tiene formato ISO 8601.") from exc
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=UTC)
    return instante.timestamp()


def _formatear_instante(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")


def _obspy():
    try:
        import obspy
    except ImportError as exc:  # pragma: no cover - depende del sidecar
        raise RuntimeError(
            "ObsPy no está instalado en el servicio de disponibilidad."
        ) from exc
    return obspy


def _leer_sds(stream: str, desde: float, hasta: float):
    """Lee del SDS local con el cliente de ObsPy."""
    obspy = _obspy()
    from obspy.clients.filesystem.sds import Client

    from . import disponibilidad

    raiz = disponibilidad.raiz_sds()
    if not raiz:
        return None
    net, sta, loc, cha = parse_stream(stream)
    cliente = Client(raiz)
    try:
        st = cliente.get_waveforms(
            net,
            sta,
            loc,
            cha,
            obspy.UTCDateTime(desde),
            obspy.UTCDateTime(hasta),
        )
    except Exception:
        return None
    if not st or not len(st):
        return None
    return st


def _leer_scart(stream: str, desde: float, hasta: float):
    """Respaldo con scart cuando el cliente SDS no encuentra el stream."""
    obspy = _obspy()
    from . import disponibilidad

    scart = disponibilidad.ruta_scart()
    if not scart:
        return None
    ventana = f"{_formatear_instante(desde)}~{_formatear_instante(hasta)}"
    intentos = []
    raiz = disponibilidad.raiz_sds()
    if raiz:
        intentos.append([scart, "-d", raiz])
    url = disponibilidad.recordstream()
    if url:
        # Import mode without --stdout tries to write to the local SDS archive
        # and fails when SEISCOMP_ROOT is read-only or has no archive folder.
        intentos.append([scart, "-I", url, "--stdout"])
    for base in intentos:
        comando = base + ["-n", stream, "-t", ventana]
        try:
            proceso = subprocess.run(
                comando,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if proceso.returncode != 0 or not proceso.stdout:
            continue
        try:
            st = obspy.read(io.BytesIO(proceso.stdout), format="MSEED")
        except Exception:
            continue
        if len(st):
            return st
    return None


_CACHE_TRAZAS: OrderedDict[tuple, tuple[float, object]] = OrderedDict()
_CACHE_TRAZAS_LOCK = threading.Lock()
_CACHE_TRAZAS_MAX = 64
_CACHE_TRAZAS_TTL_S = 600.0


def _clave_cache_traza(
    stream: str, desde: float, hasta: float
) -> tuple[str, float, float]:
    return (stream, round(float(desde), 3), round(float(hasta), 3))


def limpiar_cache_trazas() -> None:
    """Vacía la caché de trazas; útil en pruebas o tras cambiar parámetros."""
    with _CACHE_TRAZAS_LOCK:
        _CACHE_TRAZAS.clear()


def leer_traza(stream: str, desde: float, hasta: float):
    """Lee una traza del SDS o del recordstream, con caché temporal.

    Las distintas bandas y ventanas de un mismo análisis repiten la misma
    lectura de referencia y candidatas. La caché evita volver a consultar
    SDS/recordstream para la misma ventana durante pocos minutos. El llamador
    no debe modificar el Stream devuelto; ``preparar_traza`` trabaja sobre una
    copia.
    """
    clave = _clave_cache_traza(stream, desde, hasta)
    ahora = time.monotonic()
    with _CACHE_TRAZAS_LOCK:
        guardado = _CACHE_TRAZAS.get(clave)
        if guardado is not None:
            creado, traza = guardado
            if ahora - creado <= _CACHE_TRAZAS_TTL_S:
                _CACHE_TRAZAS.move_to_end(clave)
                return traza
            _CACHE_TRAZAS.pop(clave, None)
    traza = _leer_sds(stream, desde, hasta)
    if traza is None:
        traza = _leer_scart(stream, desde, hasta)
    if traza is not None:
        with _CACHE_TRAZAS_LOCK:
            _CACHE_TRAZAS[clave] = (time.monotonic(), traza)
            _CACHE_TRAZAS.move_to_end(clave)
            while len(_CACHE_TRAZAS) > _CACHE_TRAZAS_MAX:
                _CACHE_TRAZAS.popitem(last=False)
    return traza


def preparar_traza(st, *, fs: float, banda: tuple[float, float]):
    """Detrend, taper, bandpass y remuestreo de un Stream de ObsPy."""
    if st is None or not len(st):
        return None
    st = st.copy()
    try:
        st.merge(method=1, fill_value="interpolate")
    except Exception:
        pass
    if not len(st):
        return None
    traza = st[0].copy()
    try:
        traza.detrend("linear")
        traza.taper(0.05)
        if banda[0] > 0 and banda[1] > banda[0]:
            traza.filter(
                "bandpass",
                freqmin=banda[0],
                freqmax=banda[1],
                corners=4,
                zerophase=True,
            )
        if fs > 0 and abs(traza.stats.sampling_rate - fs) > 0.01:
            traza.resample(fs)
    except Exception:
        return None
    datos = np.asarray(traza.data, dtype=float)
    if datos.size < MIN_MUESTRAS or not np.any(np.isfinite(datos)):
        return None
    if not np.all(np.isfinite(datos)):
        datos = np.nan_to_num(datos, nan=0.0, posinf=0.0, neginf=0.0)
    inicio = float(traza.stats.starttime.timestamp)
    frecuencia = float(traza.stats.sampling_rate)
    if frecuencia <= 0:
        return None
    return {
        "datos": datos,
        "inicio": inicio,
        "fs": frecuencia,
        "stream": str(traza.id),
    }


def media_movil(datos: np.ndarray, muestras: int) -> np.ndarray:
    """Media móvil centrada al final de cada ventana, sin dependencias extra."""
    datos = np.asarray(datos, dtype=float)
    salida = np.full(datos.shape, np.nan, dtype=float)
    if muestras <= 0 or datos.size < muestras:
        return salida
    acumulado = np.concatenate(([0.0], np.cumsum(datos, dtype=float)))
    salida[muestras - 1 :] = (
        acumulado[muestras:] - acumulado[:-muestras]
    ) / float(muestras)
    return salida


def sta_lta_ratio(
    datos: np.ndarray,
    fs: float,
    sta_s: float,
    lta_s: float,
) -> np.ndarray:
    """Relación STA/LTA sobre la energía de la traza."""
    datos = np.asarray(datos, dtype=float)
    nsta = max(1, int(round(sta_s * fs)))
    nlta = max(nsta + 1, int(round(lta_s * fs)))
    energia = datos * datos
    sta = media_movil(energia, nsta)
    lta = media_movil(energia, nlta)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = sta / (lta + 1e-12)
    return ratio


def correlacion_max(
    referencia: np.ndarray,
    candidata: np.ndarray,
    fs: float,
    max_lag_s: float,
) -> tuple[float | None, float | None]:
    """Máximo CC normalizado y lag, con la candidata ya marginada.

    ``candidata`` debe empezar ``max_lag_s`` segundos antes de la alineación
    esperada y tener al menos ``len(referencia) + 2 * max_lag_s * fs`` muestras.
    """
    ref = np.asarray(referencia, dtype=float)
    cand = np.asarray(candidata, dtype=float)
    if ref.size < MIN_MUESTRAS or cand.size < ref.size:
        return None, None
    max_lag = max(1, int(round(max_lag_s * fs)))
    necesario = ref.size + 2 * max_lag
    if cand.size < necesario:
        return None, None
    ref = ref - np.nanmean(ref)
    cand = cand[:necesario] - np.nanmean(cand[:necesario])
    ref_energia = float(np.sum(ref * ref))
    if ref_energia <= 0:
        return None, None
    valores = np.correlate(cand, ref, mode="valid")
    acumulado = np.concatenate(([0.0], np.cumsum(cand * cand)))
    energia = acumulado[ref.size :] - acumulado[:-ref.size]
    denominador = np.sqrt(np.maximum(energia, 0.0)) * math.sqrt(ref_energia)
    cc = np.divide(
        valores,
        denominador,
        out=np.zeros_like(valores),
        where=denominador > 0,
    )
    if not np.any(np.isfinite(cc)):
        return None, None
    indice = int(np.argmax(np.abs(cc)))
    lag = (indice - max_lag) / float(fs)
    return float(cc[indice]), float(lag)


def max_sta_lta(
    ratio: np.ndarray,
    inicio: float,
    fs: float,
    desde: float,
    hasta: float,
) -> tuple[float | None, float | None]:
    """Máximo STA/LTA dentro de una ventana temporal."""
    ratio = np.asarray(ratio, dtype=float)
    if ratio.size == 0:
        return None, None
    tiempos = inicio + np.arange(ratio.size) / float(fs)
    mascara = (tiempos >= desde) & (tiempos <= hasta) & np.isfinite(ratio)
    if not np.any(mascara):
        return None, None
    indices = np.flatnonzero(mascara)
    posicion = int(indices[int(np.argmax(ratio[mascara]))])
    return float(ratio[posicion]), float(tiempos[posicion])


def racha_sobre_umbral(
    ratio: np.ndarray,
    inicio: float,
    fs: float,
    umbral: float,
    desde: float,
    hasta: float,
) -> float:
    """Duración de la racha continua sobre el umbral que contiene el pico."""
    ratio = np.asarray(ratio, dtype=float)
    if ratio.size == 0 or fs <= 0:
        return 0.0
    tiempos = inicio + np.arange(ratio.size) / float(fs)
    mascara = (tiempos >= desde) & (tiempos <= hasta) & np.isfinite(ratio)
    if not np.any(mascara):
        return 0.0
    indices = np.flatnonzero(mascara)
    pico = int(indices[int(np.argmax(ratio[mascara]))])
    if not np.isfinite(ratio[pico]) or ratio[pico] < umbral:
        return 0.0
    izquierda = pico
    derecha = pico
    while (
        izquierda - 1 >= 0
        and np.isfinite(ratio[izquierda - 1])
        and ratio[izquierda - 1] >= umbral
    ):
        izquierda -= 1
    while (
        derecha + 1 < ratio.size
        and np.isfinite(ratio[derecha + 1])
        and ratio[derecha + 1] >= umbral
    ):
        derecha += 1
    return (derecha - izquierda + 1) / float(fs)


def _psd_ventana(
    datos: np.ndarray,
    fs: float,
    banda: tuple[float, float],
) -> tuple[np.ndarray | None, np.ndarray | None, float | None]:
    """PSD multitaper de una ventana dentro de la banda."""
    datos = np.asarray(datos, dtype=float)
    if datos.size < 16 or fs <= 0:
        return None, None, None
    datos = np.nan_to_num(datos, nan=0.0, posinf=0.0, neginf=0.0)
    n = datos.size
    try:
        tapers = scipy_signal.windows.dpss(
            n, 2.0, Kmax=3, sym=False
        )
        freqs = np.fft.rfftfreq(n, d=1.0 / fs)
        psd = np.zeros(freqs.size, dtype=float)
        for taper in tapers:
            espectro = np.fft.rfft(datos * taper)
            psd += np.abs(espectro) ** 2
        psd *= 2.0 / (tapers.shape[0] * fs)
        df = float(fs / n)
    except (ValueError, TypeError):
        return None, None, None
    fmin, fmax = banda
    mascara = (
        (freqs >= fmin)
        & (freqs <= fmax)
        & np.isfinite(psd)
    )
    if int(np.count_nonzero(mascara)) < 2:
        mascara = (freqs > 0) & np.isfinite(psd)
    if int(np.count_nonzero(mascara)) < 2:
        return None, None, None
    freqs = freqs[mascara]
    psd = np.maximum(psd[mascara], 0.0)
    return freqs, psd, df


def metricas_espectrales(
    datos,
    fs: float,
    banda: tuple[float, float],
) -> dict | None:
    """Forma espectral y potencia integrada de una ventana en la banda."""
    datos = np.asarray(datos, dtype=float)
    freqs, psd, df = _psd_ventana(datos, fs, banda)
    if freqs is None or psd is None or df is None:
        return None
    total = float(np.sum(psd))
    potencia = float(total * df)
    if not math.isfinite(potencia) or potencia <= 0:
        return None
    p = psd / total
    eps = 1e-12
    if p.size > 1:
        entropia = float(-np.sum(p * np.log(p + eps)) / math.log(p.size))
    else:
        entropia = 0.0
    entropia = min(1.0, max(0.0, entropia))
    media = float(np.mean(psd))
    if media > 0:
        planitud = float(np.exp(np.mean(np.log(psd + eps))) / (media + eps))
    else:
        planitud = 0.0
    planitud = min(1.0, max(0.0, planitud))
    centro = float(np.sum(freqs * p))
    ancho = float(
        math.sqrt(
            max(0.0, float(np.sum(p * (freqs - centro) ** 2)))
        )
    )
    indice = int(np.argmax(psd))
    varianza = float(np.var(datos - float(np.mean(datos))))
    if varianza > 0:
        cuarto = float(np.mean((datos - float(np.mean(datos))) ** 4))
        kurtosis = round(cuarto / (varianza * varianza) - 3.0, 3)
        rms = math.sqrt(varianza)
        crest = float(np.max(np.abs(datos - np.mean(datos))) / rms)
        crest_factor = round(crest, 3)
    else:
        kurtosis = None
        crest_factor = None
    pendiente = None
    if freqs.size >= 2 and np.all(freqs > 0):
        try:
            pendiente = round(
                float(
                    np.polyfit(
                        np.log(freqs),
                        np.log(psd + eps),
                        1,
                    )[0]
                ),
                3,
            )
        except (ValueError, TypeError):
            pendiente = None
    return {
        "potencia": potencia,
        "entropia": round(entropia, 4),
        "planitud": round(planitud, 4),
        "frecuencia_dominante_hz": round(float(freqs[indice]), 3),
        "ancho_banda_hz": round(ancho, 3),
        "concentracion": round(float(psd[indice] / total), 4),
        "pendiente_espectral": pendiente,
        "kurtosis": kurtosis,
        "crest_factor": crest_factor,
        "muestras": int(datos.size),
    }


def _correlacion_envolvente(
    referencia: np.ndarray,
    candidata: np.ndarray,
    fs: float,
    ventana_s: float = 0.25,
) -> float | None:
    """Correlación de envolventes RMS en ventanas cortas alineadas."""
    ref = np.asarray(referencia, dtype=float)
    cand = np.asarray(candidata, dtype=float)
    n = min(ref.size, cand.size)
    if n < 16 or fs <= 0:
        return None
    paso = max(1, int(round(ventana_s * fs)))
    cantidad = n // paso
    if cantidad < 4:
        return None
    r = ref[: cantidad * paso].reshape(cantidad, paso)
    c = cand[: cantidad * paso].reshape(cantidad, paso)
    env_r = np.sqrt(np.mean(r * r, axis=1))
    env_c = np.sqrt(np.mean(c * c, axis=1))
    env_r = env_r - np.mean(env_r)
    env_c = env_c - np.mean(env_c)
    nr = float(np.linalg.norm(env_r))
    nc = float(np.linalg.norm(env_c))
    if nr <= 0 or nc <= 0:
        return None
    return round(float(np.dot(env_r, env_c) / (nr * nc)), 4)


def _coherencia_multitaper(
    referencia: np.ndarray,
    candidata: np.ndarray,
    fs: float,
    banda: tuple[float, float],
) -> float | None:
    """Coherencia cruzada multitaper en la banda indicada."""
    ref = np.asarray(referencia, dtype=float)
    cand = np.asarray(candidata, dtype=float)
    n = min(ref.size, cand.size)
    if n < 32 or fs <= 0:
        return None
    ref = np.nan_to_num(ref[:n], nan=0.0, posinf=0.0, neginf=0.0)
    cand = np.nan_to_num(cand[:n], nan=0.0, posinf=0.0, neginf=0.0)
    try:
        tapers = scipy_signal.windows.dpss(n, 2.0, Kmax=3, sym=False)
    except (ValueError, TypeError):
        return None
    sxx = np.zeros(n // 2 + 1, dtype=float)
    syy = np.zeros(n // 2 + 1, dtype=float)
    sxy = np.zeros(n // 2 + 1, dtype=complex)
    for taper in tapers:
        x = np.fft.rfft(ref * taper)
        y = np.fft.rfft(cand * taper)
        sxx += np.abs(x) ** 2
        syy += np.abs(y) ** 2
        sxy += x * np.conj(y)
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    fmin, fmax = banda
    mascara = (
        (freqs >= fmin)
        & (freqs <= fmax)
        & (sxx > 0)
        & (syy > 0)
        & np.isfinite(sxx)
        & np.isfinite(syy)
    )
    if int(np.count_nonzero(mascara)) < 2:
        return None
    coh = (np.abs(sxy[mascara]) ** 2) / (
        sxx[mascara] * syy[mascara]
    )
    if not np.any(np.isfinite(coh)):
        return None
    return round(float(np.nanmean(coh)), 4)


def _coherencia_espectral(
    referencia: np.ndarray,
    candidata: np.ndarray,
    fs: float,
    banda: tuple[float, float],
) -> tuple[float | None, float | None]:
    """Coherencia y similitud de forma espectral contra la referencia."""
    ref = np.asarray(referencia, dtype=float)
    cand = np.asarray(candidata, dtype=float)
    n = min(ref.size, cand.size)
    if n < 16 or fs <= 0:
        return None, None
    ref = np.nan_to_num(ref[:n], nan=0.0, posinf=0.0, neginf=0.0)
    cand = np.nan_to_num(cand[:n], nan=0.0, posinf=0.0, neginf=0.0)
    nperseg = max(8, min(n, NPERSEG_ESPECTRAL))
    noverlap = nperseg // 2
    try:
        freqs, coh = scipy_signal.coherence(
            ref,
            cand,
            fs=fs,
            window="hann",
            nperseg=nperseg,
            noverlap=noverlap,
            detrend="linear",
        )
    except ValueError:
        coh = None
    coherencia = None
    if coh is not None:
        fmin, fmax = banda
        mascara = (
            (freqs >= fmin)
            & (freqs <= fmax)
            & np.isfinite(coh)
        )
        if int(np.count_nonzero(mascara)) < 2:
            mascara = (freqs > 0) & np.isfinite(coh)
        if np.any(mascara):
            coherencia = float(np.nanmean(coh[mascara]))
    _freqs_r, p_ref, _df_r = _psd_ventana(ref, fs, banda)
    _freqs_c, p_cand, _df_c = _psd_ventana(cand, fs, banda)
    similitud = None
    if (
        p_ref is not None
        and p_cand is not None
        and p_ref.shape == p_cand.shape
    ):
        norma_r = float(np.linalg.norm(p_ref))
        norma_c = float(np.linalg.norm(p_cand))
        if norma_r > 0 and norma_c > 0:
            similitud = float(
                np.dot(p_ref, p_cand) / (norma_r * norma_c)
            )
    return coherencia, similitud


def _metricas_espectrales_candidato(
    traza: dict,
    template: dict | None,
    ventana_cc: dict | None,
    *,
    esperado: float,
    esperado_s: float | None,
    sta_time: float | None,
    s_sta_time: float | None,
    fs: float,
    banda: tuple[float, float],
    max_lag_s: float,
    lag_s: float | None,
) -> dict:
    """Métricas espectrales de ruido, P y S para diagnóstico."""
    datos = traza.get("datos_anchos")
    if datos is None:
        datos = traza["datos"]
    datos = np.asarray(datos, dtype=float)
    inicio = float(traza["inicio"])
    fin = inicio + datos.size / float(fs)

    def _segmento(desde: float, hasta: float) -> np.ndarray | None:
        a = max(0, int(round((desde - inicio) * fs)))
        b = min(datos.size, int(round((hasta - inicio) * fs)))
        if b - a < 16:
            return None
        return datos[a:b]

    def _snr_db(
        evento: dict | None,
        ruido: dict | None,
    ) -> float | None:
        if not evento or not ruido:
            return None
        potencia_evento = _numero(evento.get("potencia"))
        potencia_ruido = _numero(ruido.get("potencia"))
        if (
            potencia_evento is None
            or potencia_ruido is None
            or potencia_evento <= 0
            or potencia_ruido <= 0
        ):
            return None
        return round(
            10.0 * math.log10(potencia_evento / potencia_ruido), 2
        )

    tiempo_p_det = sta_time if sta_time is not None else esperado
    ancla_p = min(esperado, tiempo_p_det)
    ruido_fin = min(fin, ancla_p - 1.5)
    ruido_inicio = max(inicio, ruido_fin - VENTANA_RUIDO_S)
    ruido_datos = _segmento(ruido_inicio, ruido_fin)
    if ruido_datos is None:
        ruido_fin = min(fin, ancla_p - 0.5)
        ruido_inicio = max(inicio, ruido_fin - 4.0)
        ruido_datos = _segmento(ruido_inicio, ruido_fin)
    ruido = (
        metricas_espectrales(ruido_datos, fs, banda)
        if ruido_datos is not None
        else None
    )

    p_inicio = ancla_p - VENTANA_EVENTO_ANTES_S
    p_fin = min(
        fin,
        max(esperado, tiempo_p_det) + VENTANA_EVENTO_DESPUES_S,
    )
    p_datos = _segmento(p_inicio, p_fin)
    p_espectral = (
        metricas_espectrales(p_datos, fs, banda)
        if p_datos is not None
        else None
    )

    s_espectral = None
    s_datos = None
    ancla_s = None
    fin_s = None
    if esperado_s is not None or s_sta_time is not None:
        tiempo_s_det = (
            s_sta_time if s_sta_time is not None else esperado_s
        )
        if esperado_s is not None:
            ancla_s = min(esperado_s, tiempo_s_det)
            fin_s = max(esperado_s, tiempo_s_det)
        else:
            ancla_s = tiempo_s_det
            fin_s = tiempo_s_det
        s_inicio = ancla_s - VENTANA_EVENTO_ANTES_S
        s_fin = min(fin, fin_s + VENTANA_EVENTO_DESPUES_S)
        s_datos = _segmento(s_inicio, s_fin)
        if s_datos is not None:
            s_espectral = metricas_espectrales(s_datos, fs, banda)

    coherencia = None
    similitud = None
    coherencia_mt = None
    envolvente = None
    if (
        template is not None
        and ventana_cc is not None
        and lag_s is not None
    ):
        ref_datos = template.get("datos_anchos")
        if ref_datos is None:
            ref_datos = template.get("datos")
        ref_datos = (
            np.asarray(ref_datos, dtype=float)
            if ref_datos is not None
            else np.asarray([], dtype=float)
        )
        cand_datos = ventana_cc.get("datos_anchos")
        if cand_datos is None:
            cand_datos = ventana_cc.get("datos")
        cand_datos = (
            np.asarray(cand_datos, dtype=float)
            if cand_datos is not None
            else np.asarray([], dtype=float)
        )
        desplazamiento = int(round((max_lag_s + lag_s) * fs))
        if (
            ref_datos.size >= 16
            and 0 <= desplazamiento
            and desplazamiento + ref_datos.size <= cand_datos.size
        ):
            alineada = cand_datos[
                desplazamiento : desplazamiento + ref_datos.size
            ]
            coherencia, similitud = _coherencia_espectral(
                ref_datos, alineada, fs, banda
            )
            coherencia_mt = _coherencia_multitaper(
                ref_datos, alineada, fs, banda
            )
            envolvente = _correlacion_envolvente(
                ref_datos, alineada, fs
            )

    def _campos(prefijo: str, valores: dict | None) -> dict:
        if not valores:
            return {
                f"{prefijo}_snr_db": None,
                f"{prefijo}_entropia": None,
                f"{prefijo}_planitud": None,
                f"{prefijo}_frecuencia_dominante_hz": None,
                f"{prefijo}_ancho_banda_hz": None,
                f"{prefijo}_concentracion": None,
                f"{prefijo}_pendiente_espectral": None,
                f"{prefijo}_kurtosis": None,
                f"{prefijo}_crest_factor": None,
            }
        return {
            f"{prefijo}_snr_db": _snr_db(valores, ruido),
            f"{prefijo}_entropia": valores.get("entropia"),
            f"{prefijo}_planitud": valores.get("planitud"),
            f"{prefijo}_frecuencia_dominante_hz": valores.get(
                "frecuencia_dominante_hz"
            ),
            f"{prefijo}_ancho_banda_hz": valores.get("ancho_banda_hz"),
            f"{prefijo}_concentracion": valores.get("concentracion"),
            f"{prefijo}_pendiente_espectral": valores.get(
                "pendiente_espectral"
            ),
            f"{prefijo}_kurtosis": valores.get("kurtosis"),
            f"{prefijo}_crest_factor": valores.get("crest_factor"),
        }

    return {
        **_campos("p", p_espectral),
        **_campos("s", s_espectral),
        "coherencia_ref": (
            round(coherencia, 4) if coherencia is not None else None
        ),
        "similitud_espectral_ref": (
            round(similitud, 4) if similitud is not None else None
        ),
        "coherencia_multitaper_ref": (
            round(coherencia_mt, 4)
            if coherencia_mt is not None
            else None
        ),
        "correlacion_envolvente_ref": (
            round(envolvente, 4) if envolvente is not None else None
        ),
        "ruido_valido": ruido is not None,
        "ruido_potencia": (
            ruido.get("potencia") if ruido is not None else None
        ),
        "ruido_entropia": (
            ruido.get("entropia") if ruido is not None else None
        ),
        "ruido_planitud": (
            ruido.get("planitud") if ruido is not None else None
        ),
        "ruido_frecuencia_dominante_hz": (
            ruido.get("frecuencia_dominante_hz")
            if ruido is not None
            else None
        ),
        "ruido_ancho_banda_hz": (
            ruido.get("ancho_banda_hz") if ruido is not None else None
        ),
        "ruido_concentracion": (
            ruido.get("concentracion") if ruido is not None else None
        ),
        "ruido_pendiente_espectral": (
            ruido.get("pendiente_espectral") if ruido is not None else None
        ),
        "ruido_kurtosis": (
            ruido.get("kurtosis") if ruido is not None else None
        ),
        "ruido_crest_factor": (
            ruido.get("crest_factor") if ruido is not None else None
        ),
        "ruido_muestras": (
            ruido.get("muestras") if ruido is not None else None
        ),
        "ventana_ruido_s": (
            round(ruido_fin - ruido_inicio, 2)
            if ruido_datos is not None
            else 0.0
        ),
        "ventana_p_s": (
            round(len(p_datos) / fs, 2) if p_datos is not None else 0.0
        ),
        "ventana_s_s": (
            round(len(s_datos) / fs, 2) if s_datos is not None else 0.0
        ),
    }


def clasificar(
    *,
    cc_max: float | None,
    lag_s: float | None,
    sta_lta: float | None,
    cc_min: float,
    sta_lta_min: float,
    lag_max_s: float,
    sta_lta_racha_s: float = 0.0,
    sta_lta_persistencia_s: float = 0.0,
) -> tuple[str, str]:
    """Clasificación conservadora a partir de los dos indicadores."""
    if cc_max is None and sta_lta is None:
        return CLASIFICACION_SIN_DATOS, "No se pudo calcular la señal."
    correlacion_ok = (
        cc_max is not None
        and cc_max >= cc_min
        and lag_s is not None
        and abs(lag_s) <= lag_max_s
    )
    persistencia_ok = (
        sta_lta_persistencia_s <= 0
        or sta_lta_racha_s >= sta_lta_persistencia_s
    )
    estacion_ok = (
        sta_lta is not None
        and sta_lta >= sta_lta_min
        and persistencia_ok
    )
    if correlacion_ok and estacion_ok:
        return CLASIFICACION_PODRIA, "Correlación y STA/LTA sobre el umbral."
    if estacion_ok:
        return (
            CLASIFICACION_SENAL,
            "STA/LTA sobre el umbral en la ventana de P.",
        )
    if correlacion_ok:
        return CLASIFICACION_DEBIL, "Correlaciona, pero STA/LTA es bajo."
    return CLASIFICACION_SIN_SENAL, "Ni correlación ni STA/LTA superan el umbral."


def _ventana(traza: dict, desde: float, hasta: float):
    if traza is None:
        return None
    datos = traza["datos"]
    inicio = traza["inicio"]
    fs = traza["fs"]
    a = max(0, int(round((desde - inicio) * fs)))
    b = min(datos.size, int(round((hasta - inicio) * fs)))
    if b - a < MIN_MUESTRAS:
        return None
    resultado = {
        "datos": datos[a:b],
        "inicio": inicio + a / fs,
        "fs": fs,
        "stream": traza["stream"],
    }
    if "datos_anchos" in traza:
        resultado["datos_anchos"] = traza["datos_anchos"][a:b]
    return resultado


def _leer_ventana(stream: str, desde: float, hasta: float, fs: float, banda):
    if hasta <= desde:
        return None
    if hasta - desde > MAX_VENTANA_S:
        hasta = desde + MAX_VENTANA_S
    st = leer_traza(stream, desde, hasta)
    traza = preparar_traza(st, fs=fs, banda=banda)
    if traza is None:
        return None
    ancha = preparar_traza(st, fs=fs, banda=(0.0, 0.0))
    if ancha is not None:
        traza["datos_anchos"] = ancha["datos"]
    return traza


def _validar(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ErrorCorrelacion("El cuerpo debe ser un objeto JSON.")
    referencia = payload.get("reference")
    if not isinstance(referencia, dict):
        raise ErrorCorrelacion("Falta reference.")
    stream_ref = _texto(referencia.get("stream"))
    parse_stream(stream_ref)
    pick_ref = _instante(referencia.get("pick_time"), "reference.pick_time")
    candidatos = payload.get("candidates")
    if not isinstance(candidatos, list) or not candidatos:
        raise ErrorCorrelacion("No hay candidates.")
    if len(candidatos) > MAX_CANDIDATOS:
        raise ErrorCorrelacion(
            f"Demasiados candidatos: {len(candidatos)} (máximo {MAX_CANDIDATOS})."
        )
    fs = _numero(payload.get("fs"), 100.0)
    if fs is None or fs < 1 or fs > 500:
        raise ErrorCorrelacion("fs debe estar entre 1 y 500 Hz.")
    banda = payload.get("band") or [1.0, 10.0]
    try:
        fmin, fmax = float(banda[0]), float(banda[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise ErrorCorrelacion("band debe ser [fmin, fmax].") from exc
    if not (0 <= fmin < fmax <= fs / 2):
        raise ErrorCorrelacion("Banda inválida para la frecuencia de muestreo.")
    return {
        "stream_ref": stream_ref,
        "pick_ref": pick_ref,
        "candidatos": candidatos,
        "fs": fs,
        "banda": (fmin, fmax),
        "template_before_s": _numero(
            payload.get("template_before_s"), 1.0
        ),
        "template_after_s": _numero(payload.get("template_after_s"), 7.0),
        "candidate_before_s": _numero(
            payload.get("candidate_before_s"), 10.0
        ),
        "candidate_after_s": _numero(
            payload.get("candidate_after_s"), 30.0
        ),
        "max_lag_s": _numero(payload.get("max_lag_s"), 5.0),
        "sta_s": _numero(payload.get("sta_s"), 0.5),
        "lta_s": _numero(payload.get("lta_s"), 10.0),
        "sta_lta_before_s": _numero(
            payload.get("sta_lta_before_s"), 1.5
        ),
        "sta_lta_after_s": _numero(payload.get("sta_lta_after_s"), 4.0),
        "sta_lta_persistencia_s": _numero(
            payload.get("sta_lta_persistencia_s"), 0.0
        ),
        "cc_min": _numero(payload.get("cc_min"), 0.5),
        "sta_lta_min": _numero(payload.get("sta_lta_min"), 3.0),
    }


def analizar(payload: dict) -> dict:
    """Analiza la referencia y las candidatas; devuelve indicios por estación."""
    inicio_analisis = time.monotonic()
    params = _validar(payload)
    fs = params["fs"]
    banda = params["banda"]
    margen_ref = max(
        params["lta_s"] + params["sta_lta_before_s"],
        params["template_before_s"] + 2.0,
    )
    inicio_ref = params["pick_ref"] - margen_ref
    fin_ref = (
        params["pick_ref"]
        + max(params["template_after_s"], params["sta_lta_after_s"])
        + 2.0
    )
    traza_ref = _leer_ventana(
        params["stream_ref"], inicio_ref, fin_ref, fs, banda
    )
    if traza_ref is None:
        raise ErrorCorrelacion(
            "No se pudo leer la estación de referencia en el SDS."
        )
    template = _ventana(
        traza_ref,
        params["pick_ref"] - params["template_before_s"],
        params["pick_ref"] + params["template_after_s"],
    )
    if template is None:
        raise ErrorCorrelacion(
            "La ventana de la estación de referencia es demasiado corta."
        )
    ref_datos = template["datos"]
    max_lag = params["max_lag_s"]
    n_ref = ref_datos.size
    ratio_ref = sta_lta_ratio(
        traza_ref["datos"], fs, params["sta_s"], params["lta_s"]
    )
    sta_ref, _ = max_sta_lta(
        ratio_ref,
        traza_ref["inicio"],
        fs,
        params["pick_ref"] - params["sta_lta_before_s"],
        params["pick_ref"] + params["sta_lta_after_s"],
    )
    resultados = []
    resumen = {
        CLASIFICACION_PODRIA: 0,
        CLASIFICACION_SENAL: 0,
        CLASIFICACION_DEBIL: 0,
        CLASIFICACION_SIN_SENAL: 0,
        CLASIFICACION_SIN_DATOS: 0,
        "con_datos": 0,
        "total": 0,
    }
    for candidato in params["candidatos"]:
        if not isinstance(candidato, dict):
            continue
        stream = _texto(candidato.get("stream"))
        item = {
            "stream": stream,
            "station": _texto(candidato.get("station")),
            "distance_km": _numero(candidato.get("distance_km")),
            "expected_time": _texto(candidato.get("expected_time")),
            "status": ESTADO_SIN_DATOS,
            "clasificacion": CLASIFICACION_SIN_DATOS,
            "etiqueta": ETIQUETAS[CLASIFICACION_SIN_DATOS],
            "cc_max": None,
            "lag_s": None,
            "sta_lta_max": None,
            "sta_lta_time": None,
            "s_sta_lta_max": None,
            "s_sta_lta_time": None,
            "s_sta_lta_racha_s": None,
            "s_p_observado_s": None,
            "s_p_esperado_s": None,
            "muestras": 0,
            "motivo": "",
            "espectral": {},
        }
        try:
            parse_stream(stream)
            esperado = _instante(candidato.get("expected_time"), "expected_time")
        except ErrorCorrelacion as exc:
            item["motivo"] = str(exc)
            resultados.append(item)
            resumen[CLASIFICACION_SIN_DATOS] += 1
            resumen["total"] += 1
            continue
        esperado_s = None
        texto_s = _texto(candidato.get("expected_s_time"))
        if texto_s:
            try:
                esperado_s = _instante(texto_s, "expected_s_time")
            except ErrorCorrelacion:
                esperado_s = None
        desde = min(
            esperado
            - params["template_before_s"]
            - max_lag
            - params["candidate_before_s"],
            esperado - params["lta_s"] - params["sta_lta_before_s"] - 1.0,
        )
        hasta = max(
            esperado
            + params["template_after_s"]
            + max_lag
            + params["candidate_after_s"],
            esperado + params["sta_lta_after_s"] + 2.0,
        )
        if esperado_s is not None:
            desde = min(
                desde,
                esperado_s
                - params["lta_s"]
                - params["sta_lta_before_s"]
                - 1.0,
            )
            hasta = max(
                hasta,
                esperado_s + params["sta_lta_after_s"] + 2.0,
            )
        traza = _leer_ventana(stream, desde, hasta, fs, banda)
        if traza is None:
            item["motivo"] = "No se encontraron formas de onda."
            resultados.append(item)
            resumen[CLASIFICACION_SIN_DATOS] += 1
            resumen["total"] += 1
            continue
        item["status"] = ESTADO_CON_DATOS
        item["muestras"] = int(traza["datos"].size)
        # La candidata se arma para que la alineación esperada quede en el
        # centro del margen de lag.
        inicio_cc = (
            esperado
            - params["template_before_s"]
            - max_lag
        )
        ventana_cc = _ventana(
            traza,
            inicio_cc,
            inicio_cc + (n_ref + 2 * max_lag * fs) / fs,
        )
        if ventana_cc is None:
            item["status"] = ESTADO_DATOS_INSUFICIENTES
            item["motivo"] = "Ventana insuficiente para correlacionar."
            resultados.append(item)
            resumen[CLASIFICACION_SIN_DATOS] += 1
            resumen["total"] += 1
            continue
        cc_max, lag_s = correlacion_max(
            ref_datos,
            ventana_cc["datos"],
            fs,
            max_lag,
        )
        ratio = sta_lta_ratio(
            traza["datos"], fs, params["sta_s"], params["lta_s"]
        )
        sta_max, sta_time = max_sta_lta(
            ratio,
            traza["inicio"],
            fs,
            esperado - params["sta_lta_before_s"],
            esperado + params["sta_lta_after_s"],
        )
        racha = racha_sobre_umbral(
            ratio,
            traza["inicio"],
            fs,
            params["sta_lta_min"],
            esperado - params["sta_lta_before_s"],
            esperado + params["sta_lta_after_s"],
        )
        s_sta_max = None
        s_sta_time = None
        s_racha = None
        s_p_observado = None
        s_p_esperado = None
        if esperado_s is not None:
            s_sta_max, s_sta_time = max_sta_lta(
                ratio,
                traza["inicio"],
                fs,
                esperado_s - params["sta_lta_before_s"],
                esperado_s + params["sta_lta_after_s"],
            )
            s_racha = racha_sobre_umbral(
                ratio,
                traza["inicio"],
                fs,
                params["sta_lta_min"],
                esperado_s - params["sta_lta_before_s"],
                esperado_s + params["sta_lta_after_s"],
            )
            if sta_time is not None and s_sta_time is not None:
                s_p_observado = s_sta_time - sta_time
            s_p_esperado = esperado_s - esperado
        espectral = _metricas_espectrales_candidato(
            traza,
            template,
            ventana_cc,
            esperado=esperado,
            esperado_s=esperado_s,
            sta_time=sta_time,
            s_sta_time=s_sta_time,
            fs=fs,
            banda=banda,
            max_lag_s=max_lag,
            lag_s=lag_s,
        )
        clasificacion, motivo = clasificar(
            cc_max=cc_max,
            lag_s=lag_s,
            sta_lta=sta_max,
            cc_min=params["cc_min"],
            sta_lta_min=params["sta_lta_min"],
            lag_max_s=max_lag,
            sta_lta_racha_s=racha,
            sta_lta_persistencia_s=params["sta_lta_persistencia_s"],
        )
        item.update(
            {
                "status": ESTADO_CON_DATOS,
                "cc_max": cc_max,
                "lag_s": lag_s,
                "sta_lta_max": sta_max,
                "sta_lta_time": (
                    _formatear_instante(sta_time) if sta_time else None
                ),
                "sta_lta_racha_s": racha,
                "s_sta_lta_max": s_sta_max,
                "s_sta_lta_time": (
                    _formatear_instante(s_sta_time) if s_sta_time else None
                ),
                "s_sta_lta_racha_s": s_racha,
                "s_p_observado_s": s_p_observado,
                "s_p_esperado_s": s_p_esperado,
                "clasificacion": clasificacion,
                "etiqueta": ETIQUETAS[clasificacion],
                "motivo": motivo,
                "espectral": espectral,
            }
        )
        resultados.append(item)
        resumen[clasificacion] += 1
        resumen["con_datos"] += 1
        resumen["total"] += 1
    resumen["podrian_picarse"] = resumen[CLASIFICACION_PODRIA]
    resumen["candidatas_revision"] = (
        resumen[CLASIFICACION_PODRIA] + resumen[CLASIFICACION_SENAL]
    )
    resumen["referencia_debil"] = bool(
        sta_ref is not None and sta_ref < params["sta_lta_min"]
    )
    return {
        "version": VERSION,
        "referencia": {
            "stream": params["stream_ref"],
            "pick_time": _formatear_instante(params["pick_ref"]),
            "sta_lta_max": sta_ref,
            "muestras_template": int(n_ref),
        },
        "parametros": {
            "fs": fs,
            "band": [banda[0], banda[1]],
            "template_before_s": params["template_before_s"],
            "template_after_s": params["template_after_s"],
            "max_lag_s": max_lag,
            "sta_s": params["sta_s"],
            "lta_s": params["lta_s"],
            "sta_lta_before_s": params["sta_lta_before_s"],
            "sta_lta_after_s": params["sta_lta_after_s"],
            "sta_lta_persistencia_s": params["sta_lta_persistencia_s"],
            "cc_min": params["cc_min"],
            "sta_lta_min": params["sta_lta_min"],
        },
        "resultados": resultados,
        "resumen": resumen,
        "duracion_ms": int((time.monotonic() - inicio_analisis) * 1000),
    }


__all__ = [
    "ErrorCorrelacion",
    "analizar",
    "clasificar",
    "correlacion_max",
    "media_movil",
    "metricas_espectrales",
    "parse_stream",
    "racha_sobre_umbral",
    "sta_lta_ratio",
]
