"""Confirmación de señal para estaciones cercanas sin aportar.

Esta es la segunda etapa del indicador: lee las formas de onda de las
candidatas y aplica la regla de bandas. El resultado actualiza el reporte de
cobertura de picks y reemplaza ``señal pendiente`` por el conteo confirmado.

La correlación se delega al servicio auxiliar ``disponibilidad``; este módulo
no lee el SDS directamente.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from flask import current_app, has_app_context
from sqlalchemy import select

from app.domain.catalogs import canonical
from app.domain.catalogs.stations import distancia_km
from app.services import availability, picks_coverage

LOG = logging.getLogger(__name__)

BANDAS = (
    (0.5, 5.0),
    (1.0, 5.0),
    (1.0, 10.0),
    (2.0, 15.0),
    (3.0, 10.0),
    (2.0, 25.0),
)
MIN_BANDAS = 2
STA_LTA_MIN = 3.0
RACHA_MIN = 0.7
# Estaciones con pick propio: la ventana está centrada en el pick real, así
# que se acepta un onset impulsivo con menos persistencia. La S se acepta con
# un umbral más bajo y la coherencia S-P sigue siendo obligatoria.
RACHA_MIN_PROPIO = 0.2
S_STA_LTA_MIN_PROPIO = 2.0
# Segunda escala para fases emergentes o lejanas. La evidencia se fusiona con
# la escala impulsiva y se confirma con tiempo, S-P y múltiples bandas.
STA_LTA_MIN_EMERGENTE = 2.0
RACHA_MIN_EMERGENTE = 0.2
S_STA_LTA_MIN_EMERGENTE = 2.0
TOLERANCIA_P_CORTA_S = 4.0
TOLERANCIA_P_EMERGENTE_S = 8.0
TOLERANCIA_S_SOLA_S = 8.0
P_BEFORE_S = 3.0
P_AFTER_MIN_S = 4.0
P_AFTER_MAX_S = 12.0
MAX_EVENTOS = 50
MAX_CANDIDATAS = 30
VP_VS_DEFECTO = 1.73
SP_TOLERANCIA_DEFECTO = 6.0
SP_MIN_BANDAS = 2
SENAL_ESPECTRAL_PLANITUD_MIN = 0.052
SENAL_ESPECTRAL_PLANITUD_MIN_SIN_VERTICAL = 0.03
SENAL_ESPECTRAL_PLANITUD_FASE_MIN = 0.03
SENAL_ESPECTRAL_S_PLANITUD_MEDIANA_MIN = 0.5
SENAL_ESPECTRAL_P_PLANITUD_MAX = 0.6
SENAL_ESPECTRAL_P_PLANITUD_MEDIANA_MAX = 0.75
SENAL_ESPECTRAL_P_PLANITUD_MIN = 0.06
SENAL_ESPECTRAL_P_PLANITUD_MEDIANA_MIN = 0.25
SENAL_ESPECTRAL_S_DOMINANTE_MEDIANA = 3.0
SENAL_ESPECTRAL_P_MAX_DOMINANTE = 3.0
SENAL_ESPECTRAL_RUIDO_PENDIENTE_MAX = 1.8
SENAL_ESPECTRAL_SNR_MEDIANA_RUIDO = 3.0
SENAL_ESPECTRAL_SNR_FASE_MIN = 3.0
SENAL_ESPECTRAL_SNR_P_RESCATE_MIN = 8.0
SENAL_ESPECTRAL_SNR_MEDIANA_RESCATE = 3.0
SENAL_ESPECTRAL_SNR_MEDIANA_FASE = 6.5
ESTADOS_SENAL = {"podria_picarse", "senal_detectada"}
ESTADOS_TERMINALES = {"analizado", "sin_datos", "sin_candidatas"}


class SignalBackupError(RuntimeError):
    """No se pudo respaldar el análisis de señal antes de borrar un trabajo."""

PARAMETROS = {
    "fs": 100.0,
    "template_before_s": 1.0,
    "template_after_s": 7.0,
    "candidate_before_s": 10.0,
    "candidate_after_s": 30.0,
    "max_lag_s": 5.0,
    "sta_s": 0.5,
    "lta_s": 10.0,
    "sta_lta_before_s": 1.5,
    "sta_lta_after_s": 4.0,
    "sta_lta_persistencia_s": RACHA_MIN,
    "cc_min": 0.5,
    "sta_lta_min": STA_LTA_MIN,
}

PARAMETROS_EMERGENTE = {
    **PARAMETROS,
    "sta_s": 1.0,
    "lta_s": 20.0,
    "sta_lta_before_s": 3.0,
    "sta_lta_after_s": 8.0,
    "sta_lta_persistencia_s": RACHA_MIN_EMERGENTE,
    "sta_lta_min": STA_LTA_MIN_EMERGENTE,
}


def _max_candidatas(valor: int | None = None) -> int:
    """Candidatas por evento, configurables sin reiniciar la regla."""
    if valor is not None:
        return max(1, int(valor))
    if has_app_context():
        try:
            configurado = current_app.config.get(
                "RCS_SENAL_MAX_CANDIDATAS", MAX_CANDIDATAS
            )
            return max(1, int(configurado))
        except (TypeError, ValueError):
            pass
    return MAX_CANDIDATAS


def _vp_vs() -> float:
    """Relación Vp/Vs para estimar S-P; cae a un valor regional válido."""
    valor = VP_VS_DEFECTO
    if has_app_context():
        try:
            valor = float(
                current_app.config.get(
                    "RCS_SENAL_VP_VS", VP_VS_DEFECTO
                )
            )
        except (TypeError, ValueError):
            valor = VP_VS_DEFECTO
    if not 1.4 <= valor <= 2.2:
        return VP_VS_DEFECTO
    return valor


def _sp_tolerancia() -> float:
    valor = SP_TOLERANCIA_DEFECTO
    if has_app_context():
        try:
            valor = float(
                current_app.config.get(
                    "RCS_SENAL_SP_TOLERANCIA_S", SP_TOLERANCIA_DEFECTO
                )
            )
        except (TypeError, ValueError):
            valor = SP_TOLERANCIA_DEFECTO
    return max(0.5, valor)


def _sp_verificar() -> bool:
    if has_app_context():
        return bool(
            current_app.config.get("RCS_SENAL_SP_VERIFICAR", True)
        )
    return True


def _emergente_activa() -> bool:
    if has_app_context():
        return bool(
            current_app.config.get("RCS_SENAL_EMERGENTE", True)
        )
    return True


def _espectral_activa() -> bool:
    if has_app_context():
        return bool(
            current_app.config.get("RCS_SENAL_ESPECTRAL", False)
        )
    return False


def _confirma_espectral_por_planitud(resumen: dict) -> bool:
    planitud = _numero(resumen.get("s_planitud_min"))
    if planitud is None:
        return False
    if planitud >= SENAL_ESPECTRAL_PLANITUD_MIN:
        return True
    vertical_p = int(resumen.get("p_vertical_pos") or 0)
    return (
        planitud >= SENAL_ESPECTRAL_PLANITUD_MIN_SIN_VERTICAL
        and vertical_p == 0
    )


def _confirma_p_s_espectral(resumen: dict) -> bool:
    """Confirma P+S rechazando espectros dominados por ruido o solo S."""
    if not resumen or not _confirma_espectral_por_planitud(resumen):
        return False
    pendiente_ruido = _numero(
        resumen.get("ruido_pendiente_espectral_median")
    )
    if (
        pendiente_ruido is not None
        and pendiente_ruido > SENAL_ESPECTRAL_RUIDO_PENDIENTE_MAX
    ):
        medianas_snr = [
            valor
            for valor in (
                _numero(resumen.get("p_vertical_median")),
                _numero(resumen.get("p_horizontal_median")),
                _numero(resumen.get("s_vertical_median")),
                _numero(resumen.get("s_horizontal_median")),
            )
            if valor is not None
        ]
        if (
            not medianas_snr
            or max(medianas_snr) < SENAL_ESPECTRAL_SNR_MEDIANA_RUIDO
        ):
            return False
    p_min = _numero(resumen.get("p_planitud_min"))
    p_med = _numero(resumen.get("p_planitud_median"))
    if p_med is not None and p_med > SENAL_ESPECTRAL_P_PLANITUD_MEDIANA_MAX:
        return False
    if p_min is not None and p_min > SENAL_ESPECTRAL_P_PLANITUD_MAX:
        return False
    if (
        p_min is not None
        and p_med is not None
        and p_min < SENAL_ESPECTRAL_P_PLANITUD_MIN
        and p_med < SENAL_ESPECTRAL_P_PLANITUD_MEDIANA_MIN
    ):
        return False
    s_v_med = _numero(resumen.get("s_vertical_median"))
    p_max = _max_p_espectral(resumen)
    if (
        s_v_med is not None
        and s_v_med >= SENAL_ESPECTRAL_S_DOMINANTE_MEDIANA
        and p_max is not None
        and p_max < SENAL_ESPECTRAL_P_MAX_DOMINANTE
    ):
        return False
    s_h_max = _numero(resumen.get("s_horizontal_max"))
    s_f_med = _numero(resumen.get("s_planitud_median"))
    if (
        s_v_med is not None
        and s_v_med < 0.5
        and s_h_max is not None
        and s_h_max >= 4.0
        and s_f_med is not None
        and s_f_med >= 0.6
        and (
            _numero(resumen.get("p_vertical_max")) is not None
            and _numero(resumen.get("p_vertical_max")) < 1.5
        )
    ):
        return False
    return True


def _max_p_espectral(resumen: dict) -> float | None:
    valores = [
        valor
        for valor in (
            _numero(resumen.get("p_vertical_max")),
            _numero(resumen.get("p_horizontal_max")),
        )
        if valor is not None
    ]
    return max(valores) if valores else None


def _rescata_p_espectral(resumen: dict) -> bool:
    """Recupera una P clara cuando la regla temporal no la confirmó."""
    if not resumen or not _confirma_espectral_por_planitud(resumen):
        return False
    planitud_p = _numero(resumen.get("p_planitud_min"))
    if (
        planitud_p is not None
        and planitud_p < SENAL_ESPECTRAL_PLANITUD_FASE_MIN
    ):
        return False
    maximo_p = _max_p_espectral(resumen)
    return (
        maximo_p is not None
        and maximo_p >= SENAL_ESPECTRAL_SNR_FASE_MIN
    )


def _rescata_s_espectral(resumen: dict) -> bool:
    """Recupera una S clara cuando la regla temporal no la confirmó."""
    if not resumen or not _confirma_espectral_por_planitud(resumen):
        return False
    pos_p = int(resumen.get("p_vertical_pos") or 0) + int(
        resumen.get("p_horizontal_pos") or 0
    )
    if pos_p < 2:
        return False
    pos_s = int(resumen.get("s_vertical_pos") or 0) + int(
        resumen.get("s_horizontal_pos") or 0
    )
    if pos_s > 0:
        vertical = _numero(resumen.get("s_vertical_median"))
        horizontal = _numero(resumen.get("s_horizontal_median"))
        mediana_s = (
            (vertical is not None and vertical >= SENAL_ESPECTRAL_SNR_MEDIANA_RESCATE)
            or (
                horizontal is not None
                and horizontal >= SENAL_ESPECTRAL_SNR_MEDIANA_RESCATE
            )
        )
        maximo_p = _max_p_espectral(resumen)
        return mediana_s or (
            maximo_p is not None
            and maximo_p >= SENAL_ESPECTRAL_SNR_P_RESCATE_MIN
        )
    planitud_mediana = _numero(resumen.get("s_planitud_median"))
    return (
        planitud_mediana is not None
        and planitud_mediana >= SENAL_ESPECTRAL_S_PLANITUD_MEDIANA_MIN
    )


def _confirma_fase_espectral(resumen: dict, lado: str) -> bool:
    """Exige evidencia espectral mediana consistente en ambos componentes."""
    vertical = _numero(resumen.get(f"{lado}_vertical_median"))
    horizontal = _numero(resumen.get(f"{lado}_horizontal_median"))
    if vertical is None or horizontal is None:
        return False
    if (
        vertical < SENAL_ESPECTRAL_SNR_MEDIANA_FASE
        or horizontal < SENAL_ESPECTRAL_SNR_MEDIANA_FASE
    ):
        return False
    if lado == "s":
        return _confirma_espectral_por_planitud(resumen)
    return True


def _p_after(item: dict) -> float:
    """Ventana P máxima sin invadir el S esperado."""
    esperado = _numero(item.get("s_p_esperado_s"))
    if esperado is None:
        return P_AFTER_MIN_S
    return max(
        P_AFTER_MIN_S,
        min(P_AFTER_MAX_S, math.floor(esperado - 1.0)),
    )


def _p_after_candidato(candidato: dict) -> int:
    try:
        inicio = datetime.fromisoformat(
            str(candidato.get("expected_time")).replace("Z", "+00:00")
        )
        fin = datetime.fromisoformat(
            str(candidato.get("expected_s_time")).replace("Z", "+00:00")
        )
    except (TypeError, ValueError):
        return int(P_AFTER_MIN_S)
    s_p = (fin - inicio).total_seconds()
    return int(
        max(
            P_AFTER_MIN_S,
            min(P_AFTER_MAX_S, math.floor(s_p - 1.0)),
        )
    )


def _agrupar_p_after(
    candidatos: list[dict],
) -> list[tuple[int, list[dict]]]:
    grupos: dict[int, list[dict]] = defaultdict(list)
    for candidato in candidatos:
        grupos[_p_after_candidato(candidato)].append(candidato)
    return sorted(grupos.items())


def _pasa_tiempo_p(item: dict, ventana: str, propio: bool) -> bool:
    exp_p = _instante(item.get("expected_time"))
    p_time = _instante(item.get("sta_lta_time"))
    if exp_p is None or p_time is None:
        return True
    if propio:
        antes = despues = TOLERANCIA_P_CORTA_S
    elif ventana == "emergente":
        antes = P_BEFORE_S
        despues = TOLERANCIA_P_EMERGENTE_S
    else:
        antes = P_BEFORE_S
        despues = _p_after(item)
    diferencia = (p_time - exp_p).total_seconds()
    if diferencia < -antes or diferencia > despues:
        return False
    s_p = _numero(item.get("s_p_esperado_s"))
    if not propio and s_p is not None:
        exp_s = exp_p + timedelta(seconds=s_p)
        if p_time >= exp_s - timedelta(seconds=1.0):
            return False
    return True


def _sp_ok(item: dict, tolerancia: float) -> bool:
    observado = _numero(item.get("s_p_observado_s"))
    esperado = _numero(item.get("s_p_esperado_s"))
    if observado is None or esperado is None:
        return False
    return abs(observado - esperado) <= tolerancia


def _s_tiempo_ok(item: dict, tolerancia: float) -> bool:
    """Confirma S por tiempo cuando no hay P para calcular S-P."""
    exp_p = _instante(item.get("expected_time"))
    s_time = _instante(item.get("s_sta_lta_time"))
    esperado = _numero(item.get("s_p_esperado_s"))
    if exp_p is None or s_time is None or esperado is None:
        return False
    exp_s = exp_p + timedelta(seconds=esperado)
    return abs((s_time - exp_s).total_seconds()) <= tolerancia


def _pasa_p(item: dict, ventana: str, propio: bool) -> bool:
    sta = _numero(item.get("sta_lta_max"))
    racha = _numero(item.get("sta_lta_racha_s")) or 0.0
    if propio:
        umbral, racha_min = STA_LTA_MIN, RACHA_MIN_PROPIO
    elif ventana == "emergente":
        umbral, racha_min = (
            STA_LTA_MIN_EMERGENTE,
            RACHA_MIN_EMERGENTE,
        )
    else:
        umbral, racha_min = STA_LTA_MIN, RACHA_MIN
    return (
        (
            sta is not None
            and sta >= umbral
        )
        or (
            sta is None
            and item.get("clasificacion") in ESTADOS_SENAL
        )
    ) and racha >= racha_min and _pasa_tiempo_p(item, ventana, propio)


def _pasa_s(item: dict, ventana: str, propio: bool) -> bool:
    sta = _numero(item.get("s_sta_lta_max"))
    racha = _numero(item.get("s_sta_lta_racha_s")) or 0.0
    if propio:
        umbral, racha_min = S_STA_LTA_MIN_PROPIO, 0.0
    elif ventana == "emergente":
        umbral, racha_min = (
            S_STA_LTA_MIN_EMERGENTE,
            RACHA_MIN_EMERGENTE,
        )
    else:
        umbral, racha_min = STA_LTA_MIN, RACHA_MIN
    return (
        sta is not None
        and sta >= umbral
        and racha >= racha_min
        and (
            _sp_ok(item, _sp_tolerancia())
            or _s_tiempo_ok(item, TOLERANCIA_S_SOLA_S)
        )
    )


def _fusionar_respuestas(
    pares: list[tuple[str, dict]],
    propio_por_stream: dict[str, bool],
) -> dict:
    """Fusiona las ventanas impulsiva y emergente por stream y fase.

    Conserva la P de la ventana que la confirma mejor y la S de la ventana
    que la confirma mejor. Si ninguna confirma, conserva el mayor pico como
    evidencia para la tabla.
    """
    por_stream: dict[str, dict] = {}
    for ventana, respuesta in pares:
        for item in respuesta.get("resultados", []):
            stream = _texto(item.get("stream"))
            if not stream:
                continue
            propio = bool(propio_por_stream.get(stream))
            actual = por_stream.get(stream)
            if actual is None:
                actual = dict(item)
                actual["_ventana_p"] = ventana
                actual["_ventana_s"] = ventana
                por_stream[stream] = actual
                continue
            actual_p_ok = _pasa_p(
                actual, _texto(actual.get("_ventana_p")) or "corta", propio
            )
            nuevo_p_ok = _pasa_p(item, ventana, propio)
            if (
                nuevo_p_ok
                and not actual_p_ok
                or (
                    nuevo_p_ok == actual_p_ok
                    and (_numero(item.get("sta_lta_max")) or 0.0)
                    > (_numero(actual.get("sta_lta_max")) or 0.0)
                )
            ):
                for clave in (
                    "sta_lta_max",
                    "sta_lta_racha_s",
                    "sta_lta_time",
                    "clasificacion",
                    "cc_max",
                    "lag_s",
                    "motivo",
                    "espectral",
                ):
                    actual[clave] = item.get(clave)
                actual["_ventana_p"] = ventana
            actual_s_ok = _pasa_s(
                actual, _texto(actual.get("_ventana_s")) or "corta", propio
            )
            nuevo_s_ok = _pasa_s(item, ventana, propio)
            if (
                nuevo_s_ok
                and not actual_s_ok
                or (
                    nuevo_s_ok == actual_s_ok
                    and (_numero(item.get("s_sta_lta_max")) or 0.0)
                    > (_numero(actual.get("s_sta_lta_max")) or 0.0)
                )
            ):
                for clave in (
                    "s_sta_lta_max",
                    "s_sta_lta_racha_s",
                    "s_sta_lta_time",
                    "s_p_observado_s",
                    "s_p_esperado_s",
                ):
                    actual[clave] = item.get(clave)
                actual["_ventana_s"] = ventana
            if item.get("status") == "CON_DATOS":
                actual["status"] = "CON_DATOS"
    return {"resultados": list(por_stream.values())}


def _zona_local() -> ZoneInfo:
    nombre = "America/Santiago"
    if has_app_context():
        nombre = str(
            current_app.config.get("RCS_TIMEZONE", nombre) or nombre
        )
    try:
        return ZoneInfo(nombre)
    except Exception:  # noqa: BLE001 - zona horaria inválida
        return ZoneInfo("America/Santiago")


def _a_utc_texto(valor) -> str:
    """Convierte una hora local de catálogo al ISO UTC que usa el sidecar."""
    limpio = " ".join(
        str(valor or "").strip().replace("Z", "+00:00").split()
    )
    if not limpio:
        return ""
    try:
        instante = datetime.fromisoformat(limpio)
    except ValueError:
        return _texto(valor)
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=_zona_local())
    return instante.astimezone(UTC).isoformat()


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _numero(valor) -> float | None:
    try:
        return float(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _instante(valor) -> datetime | None:
    limpio = " ".join(str(valor or "").strip().replace("Z", "+00:00").split())
    if not limpio:
        return None
    try:
        instante = datetime.fromisoformat(limpio)
    except ValueError:
        return None
    if instante.tzinfo is not None:
        instante = instante.astimezone(UTC).replace(tzinfo=None)
    return instante


def iso_utc(valor) -> str:
    """Serializa una marca en UTC con offset explícito; lo ingenuo es UTC."""
    if valor in (None, ""):
        return ""
    if isinstance(valor, datetime):
        instante = valor
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=UTC)
        else:
            instante = instante.astimezone(UTC)
        return instante.isoformat()
    texto = _texto(valor)
    instante = _instante(texto)
    if instante is not None:
        return instante.replace(tzinfo=UTC).isoformat()
    return texto


def _normalizar(valor) -> str:
    numero = _numero(valor)
    if numero is not None:
        return f"{numero:.6f}"
    return _texto(valor)


def _normalizar_fecha(valor) -> str:
    instante = _instante(valor)
    if instante is not None:
        return instante.isoformat()
    return _texto(valor)


@lru_cache(maxsize=1)
def huella_regla() -> str:
    """Huella de la regla; cambiarla invalida todos los resultados."""
    payload = {
        "bandas": BANDAS,
        "min_bandas": MIN_BANDAS,
        **PARAMETROS,
        "emergente": _emergente_activa(),
        "parametros_emergente": PARAMETROS_EMERGENTE,
        "sta_lta_min_emergente": STA_LTA_MIN_EMERGENTE,
        "racha_min_emergente": RACHA_MIN_EMERGENTE,
        "s_sta_lta_min_emergente": S_STA_LTA_MIN_EMERGENTE,
        "tolerancia_p_corta_s": TOLERANCIA_P_CORTA_S,
        "tolerancia_p_emergente_s": TOLERANCIA_P_EMERGENTE_S,
        "tolerancia_s_sola_s": TOLERANCIA_S_SOLA_S,
        "p_before_s": P_BEFORE_S,
        "p_after_min_s": P_AFTER_MIN_S,
        "p_after_max_s": P_AFTER_MAX_S,
        "vp_vs": _vp_vs(),
        "sp_tolerancia_s": _sp_tolerancia(),
        "sp_verificar": _sp_verificar(),
        "espectral": _espectral_activa(),
        "espectral_planitud_min": SENAL_ESPECTRAL_PLANITUD_MIN,
        "espectral_planitud_min_sin_vertical": (
            SENAL_ESPECTRAL_PLANITUD_MIN_SIN_VERTICAL
        ),
        "espectral_planitud_fase_min": SENAL_ESPECTRAL_PLANITUD_FASE_MIN,
        "espectral_s_planitud_mediana_min": (
            SENAL_ESPECTRAL_S_PLANITUD_MEDIANA_MIN
        ),
        "espectral_p_planitud_max": SENAL_ESPECTRAL_P_PLANITUD_MAX,
        "espectral_p_planitud_mediana_max": (
            SENAL_ESPECTRAL_P_PLANITUD_MEDIANA_MAX
        ),
        "espectral_p_planitud_min": SENAL_ESPECTRAL_P_PLANITUD_MIN,
        "espectral_p_planitud_mediana_min": (
            SENAL_ESPECTRAL_P_PLANITUD_MEDIANA_MIN
        ),
        "espectral_s_dominante_mediana": (
            SENAL_ESPECTRAL_S_DOMINANTE_MEDIANA
        ),
        "espectral_p_max_dominante": SENAL_ESPECTRAL_P_MAX_DOMINANTE,
        "espectral_ruido_pendiente_max": (
            SENAL_ESPECTRAL_RUIDO_PENDIENTE_MAX
        ),
        "espectral_snr_mediana_ruido": (
            SENAL_ESPECTRAL_SNR_MEDIANA_RUIDO
        ),
        "espectral_snr_fase_min": SENAL_ESPECTRAL_SNR_FASE_MIN,
        "espectral_snr_p_rescate_min": (
            SENAL_ESPECTRAL_SNR_P_RESCATE_MIN
        ),
        "espectral_snr_mediana_rescate": (
            SENAL_ESPECTRAL_SNR_MEDIANA_RESCATE
        ),
        "espectral_snr_mediana_fase": (
            SENAL_ESPECTRAL_SNR_MEDIANA_FASE
        ),
    }
    crudo = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(crudo.encode("utf-8")).hexdigest()[:16]


def huella_fila(fila: dict) -> str:
    """Huella del evento y sus candidatas para reutilizar el resultado."""
    candidatas = []
    for item in fila.get("detalle") or []:
        if not isinstance(item, dict):
            continue
        candidatas.append(
            {
                "tipo": _texto(item.get("tipo")),
                "network": _texto(item.get("network")),
                "station": _texto(item.get("station")),
                "location": _texto(item.get("location")),
                "channel": _texto(item.get("channel")),
                "distance_km": _normalizar(item.get("distance_km")),
                "streams": sorted(
                    _texto(stream)
                    for stream in item.get("streams") or []
                ),
            }
        )
    candidatas.sort(
        key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False)
    )
    payload = {
        "evento": _texto(fila.get("evento")),
        "fecha_hora": _normalizar_fecha(fila.get("fecha_hora")),
        "latitud": _normalizar(fila.get("latitud")),
        "longitud": _normalizar(fila.get("longitud")),
        "profundidad_km": _normalizar(fila.get("profundidad_km")),
        "magnitud": _normalizar(fila.get("magnitud")),
        "candidatas": candidatas,
        "regla": huella_regla(),
    }
    crudo = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(crudo.encode("utf-8")).hexdigest()


def _modelo():
    from app.models import PicksSignalResult

    return PicksSignalResult


def _sesion():
    from app.extensions import db

    return db.session


def guardar_resultado(
    fuente: str,
    fila: dict,
    resultado: dict,
    *,
    analizado_en: datetime | None = None,
) -> bool:
    """Guarda el resultado vigente en la base, fuera del CSV de cobertura."""
    event_id = _texto(fila.get("evento"))
    if not event_id or not has_app_context():
        return False
    try:
        modelo = _modelo()
        sesion = _sesion()
        from app.models import utcnow

        fingerprint = huella_fila(fila)
        regla = huella_regla()
        existente = sesion.scalar(
            select(modelo).where(
                modelo.source_id == fuente,
                modelo.event_id == event_id,
                modelo.fingerprint == fingerprint,
                modelo.rule_version == regla,
            )
        )
        if existente is None:
            existente = modelo(
                source_id=fuente,
                event_id=event_id,
                fingerprint=fingerprint,
                rule_version=regla,
            )
            sesion.add(existente)
        existente.estado = _texto(resultado.get("senal_estado")) or "pendiente"
        existente.senal_n = int(resultado.get("senal_n") or 0)
        existente.senal_estaciones = _texto(
            resultado.get("senal_estaciones")
        )
        existente.detalle = resultado.get("detalle") or None
        existente.error = _texto(resultado.get("error"))
        instante = analizado_en or utcnow()
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=UTC)
        else:
            instante = instante.astimezone(UTC)
        existente.analizado_en = instante
        sesion.commit()
        return True
    except Exception:  # noqa: BLE001 - la caché no debe romper el análisis
        LOG.exception("No se pudo guardar el resultado de señal")
        try:
            _sesion().rollback()
        except Exception:  # noqa: BLE001
            pass
        return False


def mapa_resultados(
    fuente: str,
    filas: list[dict],
) -> dict[tuple[str, str], object]:
    """Resultados vigentes por (evento, huella) para todas las filas."""
    if not has_app_context():
        return {}
    claves = []
    for fila in filas:
        event_id = _texto(fila.get("evento"))
        if not event_id:
            continue
        claves.append((event_id, huella_fila(fila)))
    return mapa_resultados_por_claves(fuente, claves)


def _resultados_vigentes(fuente: str, event_ids: list[str]) -> list:
    if not has_app_context() or not event_ids:
        return []
    regla = huella_regla()
    try:
        modelo = _modelo()
        sesion = _sesion()
        return sesion.scalars(
            select(modelo).where(
                modelo.source_id == fuente,
                modelo.rule_version == regla,
                modelo.event_id.in_(event_ids),
                modelo.estado.in_(sorted(ESTADOS_TERMINALES)),
            )
        ).all()
    except Exception:  # noqa: BLE001 - sin base se usa el CSV
        LOG.exception("No se pudieron leer los resultados de señal")
        try:
            _sesion().rollback()
        except Exception:  # noqa: BLE001
            pass
        return []


def mapa_resultados_por_claves(
    fuente: str,
    claves: list[tuple[str, str]],
) -> dict[tuple[str, str], object]:
    """Resultados vigentes para claves ``(evento, huella)`` ya calculadas."""
    claves = [
        (event_id, huella)
        for event_id, huella in claves
        if event_id and huella
    ]
    if not claves:
        return {}
    claves_set = set(claves)
    event_ids = sorted({event_id for event_id, _ in claves})
    resultados = _resultados_vigentes(fuente, event_ids)
    return {
        (_texto(resultado.event_id), resultado.fingerprint): resultado
        for resultado in resultados
        if (_texto(resultado.event_id), resultado.fingerprint) in claves_set
    }


def resultados_por_evento(
    fuente: str,
    event_ids,
) -> dict[str, list[object]]:
    """Resultados vigentes agrupados por evento, sin calcular huellas."""
    ids = sorted(
        {
            _texto(event_id)
            for event_id in event_ids or ()
            if _texto(event_id)
        }
    )
    if not ids:
        return {}
    agrupados: dict[str, list[object]] = defaultdict(list)
    for resultado in _resultados_vigentes(fuente, ids):
        event_id = _texto(resultado.event_id)
        if event_id:
            agrupados[event_id].append(resultado)
    return dict(agrupados)


def resultado_evento(
    workspace: Path,
    fuente: str,
    event_id: str,
):
    """Resultado vigente de un evento concreto, o ``None``."""
    event_id = _texto(event_id)
    if not event_id:
        return None
    fila = picks_coverage.fila_evento(workspace, fuente, event_id)
    if fila is None:
        return None
    return mapa_resultados(fuente, [fila]).get(
        (event_id, huella_fila(fila))
    )


def campos_desde_resultado(resultado) -> dict:
    actualizado = iso_utc(resultado.analizado_en)
    return {
        "senal_n": int(resultado.senal_n or 0),
        "senal_estaciones": resultado.senal_estaciones or "",
        "senal_estado": resultado.estado or "pendiente",
        "senal_actualizado": actualizado,
    }


def importar_reporte(
    workspace: Path,
    fuente: str,
    *,
    estricto: bool = False,
) -> int:
    """Lleva a la base los resultados que solo están en el CSV.

    ``estricto`` se usa antes de borrar un trabajo: si no se puede guardar,
    se levanta ``SignalBackupError`` para no perder el resultado.
    """
    if not has_app_context():
        if estricto:
            raise SignalBackupError(
                "No hay contexto de aplicación para respaldar la señal."
            )
        return 0
    filas = picks_coverage.leer(workspace, fuente)
    if not filas:
        return 0
    mapa = mapa_resultados(fuente, filas)
    importados = 0
    for fila in filas:
        if fila.get("senal_estado") not in ESTADOS_TERMINALES:
            continue
        event_id = _texto(fila.get("evento"))
        if not event_id or (event_id, huella_fila(fila)) in mapa:
            continue
        resultado = {
            "senal_n": int(fila.get("senal_n") or 0),
            "senal_estaciones": _texto(fila.get("senal_estaciones")),
            "senal_estado": _texto(fila.get("senal_estado")),
            "detalle": {},
        }
        guardado = guardar_resultado(
            fuente,
            fila,
            resultado,
            analizado_en=_instante(fila.get("senal_actualizado")),
        )
        if not guardado and estricto:
            raise SignalBackupError(
                f"No se pudo respaldar la señal de {event_id} ({fuente})."
            )
        if guardado:
            importados += 1
    return importados


def completar_reporte(workspace: Path, fuente: str) -> int:
    """Repuebla el CSV con los resultados vigentes de la base."""
    if not has_app_context():
        return 0
    importar_reporte(workspace, fuente)
    filas = picks_coverage.leer(workspace, fuente)
    if not filas:
        return 0
    mapa = mapa_resultados(fuente, filas)
    if not mapa:
        return 0
    cambios: dict[str, dict] = {}
    for fila in filas:
        if int(fila.get("total_n") or 0) <= 0:
            continue
        event_id = _texto(fila.get("evento"))
        resultado = mapa.get((event_id, huella_fila(fila)))
        if resultado is None:
            continue
        campos = campos_desde_resultado(resultado)
        if (
            str(fila.get("senal_n") or "0") == str(campos["senal_n"])
            and _texto(fila.get("senal_estaciones"))
            == campos["senal_estaciones"]
            and _texto(fila.get("senal_estado")) == campos["senal_estado"]
        ):
            continue
        cambios[event_id] = campos
    if not cambios:
        return 0
    return picks_coverage.actualizar_senales(workspace, fuente, cambios)


def ruta_resumen(workspace: Path, fuente: str) -> Path:
    return Path(workspace) / "resultados" / f"senal_ultimo_{fuente}.json"


def guardar_resumen(workspace: Path, fuente: str, resumen: dict) -> None:
    destino = ruta_resumen(workspace, fuente)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if resumen.get("actualizado"):
        resumen = {
            **resumen,
            "actualizado": iso_utc(resumen.get("actualizado")),
        }
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        temporal.write_text(
            json.dumps(resumen, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporal.replace(destino)
    except OSError:
        LOG.exception("No se pudo guardar el resumen de señal")
    finally:
        temporal.unlink(missing_ok=True)


def leer_resumen(workspace: Path, fuente: str) -> dict:
    destino = ruta_resumen(workspace, fuente)
    if not destino.is_file():
        return {}
    try:
        datos = json.loads(destino.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _es_vertical(stream: str) -> bool:
    return bool(stream) and stream.split(".")[-1].endswith("Z")


def _es_horizontal(stream: str) -> bool:
    canal = stream.split(".")[-1].upper() if stream else ""
    return canal.endswith(("E", "N"))


MAX_STREAMS_ESTACION = 3
MAX_HORIZONTALES_ESTACION = 2


def _prioridad_banda(stream: str) -> int:
    """Prefiere canales de mayor frecuencia (HH/HN, BH, LH)."""
    canal = _texto(stream).split(".")[-1].upper()
    prefijo = canal[:2]
    if prefijo in ("HH", "HN", "EH", "SH"):
        return 0
    if prefijo == "BH":
        return 1
    if prefijo in ("LH", "VH"):
        return 3
    return 2


def _prioridad_canal(stream: str) -> int:
    """Ordena verticales primero, por banda de frecuencia."""
    if not _es_vertical(stream):
        return 99
    return _prioridad_banda(stream)


def _streams_verticales(item: dict) -> list[str]:
    """Verticales de la estación, del más apto al menos apto."""
    stream_ids = []
    valor = item.get("streams") or item.get("stream_ids") or []
    if isinstance(valor, str):
        candidatos = [parte.strip() for parte in valor.split(";")]
    else:
        candidatos = list(valor)
    for stream in candidatos:
        limpio = _texto(stream)
        if limpio and _es_vertical(limpio) and limpio not in stream_ids:
            stream_ids.append(limpio)
    if not stream_ids:
        network = _texto(item.get("network"))
        station = _texto(item.get("station"))
        location = _texto(item.get("location"))
        channel = _texto(item.get("channel"))
        if network and station and channel:
            stream_ids.append(
                f"{network}.{station}.{location}.{channel[:-1]}Z"
            )
    ordenados = sorted(
        enumerate(stream_ids),
        key=lambda par: (_prioridad_canal(par[1]), par[0]),
    )
    return [stream for _posicion, stream in ordenados][:MAX_STREAMS_ESTACION]


def _stream_vertical(item: dict) -> str:
    streams = _streams_verticales(item)
    return streams[0] if streams else ""


def _streams_horizontales(item: dict) -> list[str]:
    """Horizontales de la estación, para detectar S."""
    valor = item.get("streams") or item.get("stream_ids") or []
    if isinstance(valor, str):
        candidatos = [parte.strip() for parte in valor.split(";")]
    else:
        candidatos = list(valor)
    horizontales = [
        stream
        for stream in candidatos
        if _texto(stream) and _es_horizontal(_texto(stream))
    ]
    if not horizontales:
        # El arribo o el inventario puede traer solo el vertical; probar las
        # horizontales del mismo canal (HHZ -> HHE/HHN, BHZ -> BHE/BHN).
        for vertical in _streams_verticales(item):
            partes = vertical.split(".")
            if len(partes) != 4:
                continue
            base = partes[3][:-1]
            for sufijo in ("E", "N"):
                stream = ".".join(partes[:3] + [base + sufijo])
                if stream not in horizontales:
                    horizontales.append(stream)
    vistos = []
    for stream in horizontales:
        if stream not in vistos:
            vistos.append(stream)
    vistos.sort(key=lambda stream: (_prioridad_banda(stream), stream))
    return vistos[:MAX_HORIZONTALES_ESTACION]


def _distancia_evento(evento: dict, fila: dict) -> float | None:
    """Distancia de una estación al evento, con respaldo desde coordenadas.

    En los arribos canónicos ``distance_km`` viene en grados (distancia de
    SeisComp), no en kilómetros. Por eso se prioriza el cálculo geodésico.
    """
    lat_evento = _numero(evento.get("latitude"))
    lon_evento = _numero(evento.get("longitude"))
    lat = _numero(fila.get("station_latitude"))
    lon = _numero(fila.get("station_longitude"))
    if None not in (lat_evento, lon_evento, lat, lon):
        return distancia_km(lat_evento, lon_evento, lat, lon)
    return _numero(fila.get("distance_km"))


def _item_detalle(
    tipo: str,
    fila: dict,
    distancia: float,
    fases: list[str] | None = None,
    *,
    pick_time: str = "",
    pick_s_time: str = "",
) -> dict:
    verticales = _streams_verticales(fila)
    horizontales = [
        stream
        for stream in _streams_horizontales(fila)
        if stream not in verticales
    ]
    return {
        "tipo": tipo,
        "network": _texto(fila.get("network")),
        "station": _texto(fila.get("station")),
        "location": _texto(fila.get("location")),
        "channel": _texto(fila.get("channel")),
        "distance_km": round(float(distancia), 1),
        "fase": "",
        "fases": sorted(
            {_texto(fase) for fase in (fases or []) if _texto(fase)}
        ),
        "streams": verticales + horizontales,
        "pick_time": _texto(pick_time),
        "pick_s_time": _texto(pick_s_time),
        "pick_status": _texto(fila.get("pick_status")),
        "pick_method": _texto(fila.get("pick_method")),
        "pick_author": _texto(fila.get("pick_author")),
        "evidence": _texto(fila.get("evidence")),
        "waveform_status": _texto(fila.get("waveform_status")),
        "availability_source": _texto(fila.get("availability_source")),
    }


def detalle_ampliado(
    evento: dict,
    detalle: list[dict] | None,
    arribos: list[dict] | None,
    sin_arribos: list[dict] | None,
    radio_km: float | None,
) -> list[dict]:
    """Agrega estaciones hasta el radio de revisión, sin duplicar.

    Incluye tanto estaciones sin picar como picadas no usadas. Es la misma
    lista revisable: lo importante es que estén dentro del radio y tengan
    verticales disponibles.
    """
    base = [item for item in (detalle or []) if isinstance(item, dict)]
    if radio_km is None:
        return base
    radio = float(radio_km)
    picks_s: dict[tuple[str, str], str] = {}
    for arribo in arribos or []:
        if not isinstance(arribo, dict):
            continue
        if not _texto(arribo.get("phase")).upper().startswith("S"):
            continue
        clave = (
            _texto(arribo.get("network")),
            _texto(arribo.get("station")),
        )
        if clave[0] and clave[1] and clave not in picks_s:
            picks_s[clave] = _texto(arribo.get("pick_time"))

    # Los archivos canónicos mandan: al reanalizar no se reutiliza el detalle
    # antiguo, que puede no traer las horizontales ni los picks propios.
    canonicos: dict[tuple[str, str], dict] = {}
    presentes: set[tuple[str, str]] = set()
    for arribo in arribos or []:
        if not isinstance(arribo, dict):
            continue
        if not _texto(arribo.get("phase")).upper().startswith("P"):
            continue
        red = _texto(arribo.get("network"))
        estacion = _texto(arribo.get("station"))
        clave = (red, estacion)
        if not red or not estacion:
            continue
        presentes.add(clave)
        if arribo.get("is_used_in_solution") is True:
            continue
        if clave in canonicos:
            continue
        distancia = _distancia_evento(evento, arribo)
        if distancia is None or distancia > radio:
            continue
        if not _streams_verticales(arribo):
            continue
        canonicos[clave] = _item_detalle(
            "no_usada",
            arribo,
            distancia,
            [arribo.get("phase")],
            pick_time=_texto(arribo.get("pick_time")),
            pick_s_time=picks_s.get(clave, ""),
        )
    for fila in sin_arribos or []:
        if not isinstance(fila, dict):
            continue
        red = _texto(fila.get("network"))
        estacion = _texto(fila.get("station"))
        clave = (red, estacion)
        if not red or not estacion:
            continue
        presentes.add(clave)
        if clave in canonicos:
            continue
        if _texto(fila.get("evidence")).upper() == "SIN_EVIDENCIA":
            continue
        if _texto(fila.get("waveform_status")).upper() == "SIN_DATOS":
            continue
        distancia = _distancia_evento(evento, fila)
        if distancia is None or distancia > radio:
            continue
        if not _streams_verticales(fila):
            continue
        canonicos[clave] = _item_detalle("sin_picar", fila, distancia)
    for item in base:
        red = _texto(item.get("network"))
        estacion = _texto(item.get("station"))
        clave = (red, estacion)
        if not red or not estacion or clave in presentes:
            continue
        canonicos.setdefault(clave, item)
    salida = list(canonicos.values())
    salida.sort(
        key=lambda item: (_numero(item.get("distance_km")) or 0.0)
    )
    return salida


def distancias_canonicas(
    workspace: Path,
    fuente: str,
    event_ids: set[str] | None = None,
) -> dict[str, dict[str, float]]:
    """Distancias por evento y estación a partir de los archivos canónicos.

    Sirve como respaldo para resultados antiguos que no guardaron
    ``distancias`` en su detalle de señal. Si se pasan ``event_ids``, solo se
    leen y calculan esos eventos.
    """
    workspace = Path(workspace)
    objetivos = None
    if event_ids is not None:
        objetivos = {
            _texto(event_id) for event_id in event_ids if _texto(event_id)
        }
        if not objetivos:
            return {}
    eventos = {
        _texto(evento.get("event_id")): evento
        for evento in canonical.leer_canonico(workspace, fuente)
        if _texto(evento.get("event_id"))
        and (objetivos is None or _texto(evento.get("event_id")) in objetivos)
    }
    salida: dict[str, dict[str, float]] = defaultdict(dict)

    def agregar(fila: dict) -> None:
        if not isinstance(fila, dict):
            return
        event_id = _texto(fila.get("event_id"))
        evento = eventos.get(event_id)
        if evento is None:
            return
        red = _texto(fila.get("network"))
        estacion = _texto(fila.get("station"))
        if not red or not estacion:
            return
        distancia = _distancia_evento(evento, fila)
        if distancia is None:
            return
        etiqueta = _etiqueta(red, estacion)
        actual = salida[event_id].get(etiqueta)
        if actual is None or distancia < actual:
            salida[event_id][etiqueta] = round(float(distancia), 1)

    if objetivos is None:
        estaciones = canonical.leer_estaciones_sin_arribos(workspace, fuente)
        arribos = canonical.leer_arribos(workspace, fuente)
    else:
        estaciones = canonical.leer_estaciones_sin_arribos_eventos(
            workspace, fuente, objetivos
        )
        arribos = canonical.leer_arribos_eventos(
            workspace, fuente, objetivos
        )
    for fila in estaciones:
        agregar(fila)
    for fila in arribos:
        agregar(fila)
    return {
        event_id: dict(distancias)
        for event_id, distancias in salida.items()
    }


def _etiqueta(network: str, station: str) -> str:
    return f"{network}.{station}" if network else station


def _picks_evento(evento: dict, arribos: list[dict]) -> list[dict]:
    instante = _instante(evento.get("event_time"))
    lat = _numero(evento.get("latitude"))
    lon = _numero(evento.get("longitude"))
    if instante is None or lat is None or lon is None:
        return []
    picks = []
    for arribo in arribos:
        if not _texto(arribo.get("phase")).upper().startswith("P"):
            continue
        lat_estacion = _numero(arribo.get("station_latitude"))
        lon_estacion = _numero(arribo.get("station_longitude"))
        llegada = _instante(arribo.get("pick_time"))
        if lat_estacion is None or lon_estacion is None or llegada is None:
            continue
        segundos = (llegada - instante).total_seconds()
        if segundos <= 0:
            continue
        stream = "{}.{}.{}.{}".format(
            _texto(arribo.get("network")),
            _texto(arribo.get("station")),
            _texto(arribo.get("location")),
            _texto(arribo.get("channel")),
        )
        picks.append(
            {
                "distance_km": distancia_km(
                    lat, lon, lat_estacion, lon_estacion
                ),
                "segundos": segundos,
                "stream": stream,
                "station": _etiqueta(
                    _texto(arribo.get("network")),
                    _texto(arribo.get("station")),
                ),
                "pick_time": _texto(arribo.get("pick_time")),
                "usada": arribo.get("is_used_in_solution") is True,
            }
        )
    return picks


def _ajuste(evento: dict, picks: list[dict]) -> tuple[float, float]:
    """Ajuste t = a + b * distancia hipocentral."""
    profundidad = _numero(evento.get("depth_km")) or 0.0
    usados = [pick for pick in picks if pick["usada"]]
    base = usados if len(usados) >= 3 else picks
    puntos = [
        (
            math.hypot(pick["distance_km"], profundidad),
            pick["segundos"],
        )
        for pick in base
        if pick.get("distance_km") is not None
    ]
    if len(puntos) < 3:
        return 0.0, 1.0 / 6.0
    xs = np.array([punto[0] for punto in puntos])
    ys = np.array([punto[1] for punto in puntos])
    try:
        pendiente, intercepto = np.polyfit(xs, ys, 1)
    except (np.linalg.LinAlgError, ValueError):
        return 0.0, 1.0 / 6.0
    if not np.isfinite(pendiente) or not np.isfinite(intercepto):
        return 0.0, 1.0 / 6.0
    if pendiente <= 0 or intercepto < 0:
        return 0.0, 1.0 / 6.0
    return float(intercepto), float(pendiente)


def _candidatos(
    evento: dict,
    detalle: list[dict],
    intercepto: float,
    pendiente: float,
    max_candidatas: int,
) -> list[dict]:
    instante = _instante(evento.get("event_time"))
    profundidad = _numero(evento.get("depth_km")) or 0.0
    if instante is None:
        return []
    max_candidatas = _max_candidatas(max_candidatas)
    vp_vs = _vp_vs()
    pendiente_p = pendiente if 0.03 <= pendiente <= 0.5 else 1.0 / 6.0
    por_estacion: dict[tuple[str, str], dict] = {}
    for item in detalle:
        verticales = _streams_verticales(item)
        distancia = _numero(item.get("distance_km"))
        if not verticales or distancia is None:
            continue
        horizontales = [
            stream
            for stream in _streams_horizontales(item)
            if stream not in verticales
        ][:MAX_HORIZONTALES_ESTACION]
        if horizontales:
            # Reserva al menos un stream para la S horizontal sin perder
            # los verticales que ya se usaban para la P.
            if len(verticales) >= MAX_STREAMS_ESTACION:
                verticales = verticales[: MAX_STREAMS_ESTACION - 1]
            horizontales = horizontales[
                : MAX_STREAMS_ESTACION - len(verticales)
            ]
        streams = verticales + horizontales
        hipo = math.hypot(distancia, profundidad)
        esperado = _instante(item.get("pick_time"))
        if esperado is None:
            esperado = instante + timedelta(
                seconds=intercepto + pendiente * hipo
            )
        s_p = max(0.0, (vp_vs - 1.0) * pendiente_p * hipo)
        esperado_s = _instante(item.get("pick_s_time"))
        if esperado_s is None:
            esperado_s = esperado + timedelta(seconds=s_p)
        network_base = _texto(item.get("network"))
        station_base = _texto(item.get("station"))
        location_base = _texto(item.get("location"))
        for stream in streams:
            partes = stream.split(".")
            if len(partes) == 4:
                network, station, location, canal = partes
            else:
                network = network_base
                station = station_base
                location = location_base
                canal = stream.split(".")[-1]
            if not network or not station:
                continue
            componente = (
                "horizontal" if _es_horizontal(stream) else "vertical"
            )
            clave = (network, station)
            grupo = por_estacion.setdefault(
                clave,
                {
                    "distancia": distancia,
                    "streams": [],
                    "vistos": set(),
                    "origen": _texto(item.get("tipo")) or "sin_picar",
                    "pick_status": _texto(item.get("pick_status")),
                    "pick_method": _texto(item.get("pick_method")),
                    "pick_author": _texto(item.get("pick_author")),
                },
            )
            grupo["distancia"] = min(grupo["distancia"], distancia)
            if _texto(item.get("tipo")) == "no_usada":
                grupo["origen"] = "no_usada"
                grupo["pick_status"] = _texto(item.get("pick_status"))
                grupo["pick_method"] = _texto(item.get("pick_method"))
                grupo["pick_author"] = _texto(item.get("pick_author"))
            elif not grupo.get("pick_status"):
                grupo["pick_status"] = _texto(item.get("pick_status"))
                grupo["pick_method"] = _texto(item.get("pick_method"))
                grupo["pick_author"] = _texto(item.get("pick_author"))
            if stream in grupo["vistos"]:
                continue
            grupo["vistos"].add(stream)
            grupo["streams"].append(
                {
                    "stream": stream,
                    "station": (
                        f"AVAIL {network}.{station}.{location}.{canal}"
                    ),
                    "distance_km": round(distancia, 1),
                    "expected_time": esperado.isoformat(),
                    "expected_s_time": esperado_s.isoformat(),
                    "etiqueta": _etiqueta(network, station),
                    "origen": grupo["origen"],
                    "pick_status": grupo.get("pick_status", ""),
                    "pick_method": grupo.get("pick_method", ""),
                    "pick_author": grupo.get("pick_author", ""),
                    "componente": componente,
                    "pick_propio": bool(_texto(item.get("pick_time"))),
                    "_prioridad_canal": _prioridad_canal(stream),
                }
            )
    ordenados = sorted(
        por_estacion.items(),
        key=lambda par: (par[1]["distancia"], par[0][0], par[0][1]),
    )
    salida = []
    for _clave, grupo in ordenados[:max_candidatas]:
        streams = sorted(
            grupo["streams"],
            key=lambda item: (
                item["_prioridad_canal"],
                item["stream"],
            ),
        )
        for candidato in streams:
            candidato.pop("_prioridad_canal", None)
        salida.extend(streams)
    return salida


def _payload(
    referencia: dict,
    candidatos: list[dict],
    banda: tuple[float, float],
    parametros: dict | None = None,
) -> dict:
    return {
        "reference": {
            "stream": referencia["stream"],
            "pick_time": _a_utc_texto(referencia["pick_time"]),
            "distance_km": round(referencia["distance_km"], 1),
        },
        "candidates": [
            {
                "stream": candidato["stream"],
                "station": candidato["station"],
                "distance_km": candidato["distance_km"],
                "expected_time": _a_utc_texto(
                    candidato["expected_time"]
                ),
                "expected_s_time": _a_utc_texto(
                    candidato.get("expected_s_time", "")
                ),
            }
            for candidato in candidatos
        ],
        "band": [banda[0], banda[1]],
        **(parametros or PARAMETROS),
    }


def _etiqueta_banda(banda: tuple[float, float]) -> str:
    return f"{banda[0]:g}-{banda[1]:g}"


def _combinar(
    respuestas: list[tuple[tuple[float, float], dict]],
    candidatos: list[dict],
    referencia: dict | None = None,
) -> dict:
    por_estacion = {
        candidato["station"]: candidato["etiqueta"]
        for candidato in candidatos
    }
    componente_por_stream = {
        _texto(candidato.get("stream")): (
            _texto(candidato.get("componente")) or "vertical"
        )
        for candidato in candidatos
        if _texto(candidato.get("stream"))
    }
    propio_por_stream = {
        _texto(candidato.get("stream")): bool(candidato.get("pick_propio"))
        for candidato in candidatos
        if _texto(candidato.get("stream"))
    }
    etiquetas = set(por_estacion.values())
    bandas: dict[str, set[str]] = defaultdict(set)
    canales: dict[str, dict[str, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    canales_con_datos: dict[str, set[str]] = defaultdict(set)
    debiles: dict[str, set[str]] = defaultdict(set)
    s_bandas: dict[str, set[str]] = defaultdict(set)
    s_confirma: dict[str, set[str]] = defaultdict(set)
    s_disponible = False
    tolerancia_sp = _sp_tolerancia()
    metricas: dict[str, dict] = {}
    con_datos = False
    for banda, respuesta in respuestas:
        for item in respuesta.get("resultados", []):
            station = _texto(item.get("station"))
            if not station.startswith("AVAIL") or station.endswith(" NEG"):
                continue
            if item.get("status") == "CON_DATOS":
                con_datos = True
            etiqueta = por_estacion.get(station)
            if etiqueta is None:
                partes = station.replace("AVAIL ", "").split(".")
                if len(partes) >= 2:
                    posible = _etiqueta(partes[0], partes[1])
                    if posible in etiquetas:
                        etiqueta = posible
            if etiqueta is None:
                continue
            clave_metrica = _texto(item.get("stream")) or station
            componente = componente_por_stream.get(clave_metrica)
            if componente not in ("vertical", "horizontal"):
                componente = (
                    "horizontal"
                    if _es_horizontal(clave_metrica)
                    else "vertical"
                )
            es_vertical = componente == "vertical"
            propio = propio_por_stream.get(clave_metrica, False)
            ventana_p = _texto(item.get("_ventana_p")) or "corta"
            ventana_s = _texto(item.get("_ventana_s")) or "corta"
            banda_etiqueta = _etiqueta_banda(banda)
            if item.get("status") == "CON_DATOS" and es_vertical:
                canales_con_datos[etiqueta].add(clave_metrica)
            metricas.setdefault(clave_metrica, {})[
                banda_etiqueta
            ] = {
                "status": item.get("status"),
                "clasificacion": item.get("clasificacion"),
                "componente": componente,
                "pick_propio": propio,
                "ventana_p": ventana_p,
                "ventana_s": ventana_s,
                "cc_max": item.get("cc_max"),
                "lag_s": item.get("lag_s"),
                "sta_lta_max": item.get("sta_lta_max"),
                "sta_lta_racha_s": item.get("sta_lta_racha_s"),
                "sta_lta_time": item.get("sta_lta_time"),
                "expected_time": item.get("expected_time"),
                "s_sta_lta_max": item.get("s_sta_lta_max"),
                "s_sta_lta_racha_s": item.get("s_sta_lta_racha_s"),
                "s_sta_lta_time": item.get("s_sta_lta_time"),
                "s_p_observado_s": item.get("s_p_observado_s"),
                "s_p_esperado_s": item.get("s_p_esperado_s"),
                "motivo": item.get("motivo"),
                "espectral": item.get("espectral") or {},
            }
            if item.get("status") != "CON_DATOS":
                continue
            if item.get("s_sta_lta_max") is not None:
                s_disponible = True
            s_sta = _numero(item.get("s_sta_lta_max"))
            s_racha = _numero(item.get("s_sta_lta_racha_s")) or 0.0
            if propio:
                s_umbral, s_racha_min = S_STA_LTA_MIN_PROPIO, 0.0
            elif ventana_s == "emergente":
                s_umbral, s_racha_min = (
                    S_STA_LTA_MIN_EMERGENTE,
                    RACHA_MIN_EMERGENTE,
                )
            else:
                s_umbral, s_racha_min = STA_LTA_MIN, RACHA_MIN
            if (
                s_sta is not None
                and s_sta >= s_umbral
                and s_racha >= s_racha_min
            ):
                s_bandas[etiqueta].add(banda_etiqueta)
                if (
                    _sp_ok(item, tolerancia_sp)
                    or _s_tiempo_ok(item, TOLERANCIA_S_SOLA_S)
                ):
                    s_confirma[etiqueta].add(banda_etiqueta)
            # La P se acepta en verticales y, para estaciones con pick propio,
            # también en horizontales como respaldo. Las horizontales no
            # cuentan como un vertical adicional en la regla de "Dudosa".
            p_ok = _pasa_p(item, ventana_p, propio)
            if p_ok:
                bandas[etiqueta].add(banda_etiqueta)
                if es_vertical:
                    canales[etiqueta][clave_metrica].add(banda_etiqueta)
            elif (
                es_vertical
                and item.get("clasificacion") == "senal_debil"
            ):
                debiles[etiqueta].add(banda_etiqueta)
    claras = {
        etiqueta: sorted(valores)
        for etiqueta, valores in bandas.items()
        if len(valores) >= MIN_BANDAS
    }
    dudosas: dict[str, dict] = {}
    for etiqueta, valores in list(claras.items()):
        disponibles = canales_con_datos.get(etiqueta, set())
        con_senal = canales.get(etiqueta) or {}
        if len(disponibles) < 2 or len(con_senal) != 1:
            continue
        stream_ok = next(iter(con_senal))
        sin_senal = sorted(disponibles - {stream_ok})
        canal_ok = stream_ok.split(".")[-1] or stream_ok
        canales_sin = ", ".join(
            stream.split(".")[-1] or stream for stream in sin_senal
        )
        dudosas[etiqueta] = {
            "senal": (
                f"Dudosa: solo {canal_ok}; "
                f"{canales_sin} sin señal"
            ),
            "stream": stream_ok,
            "bandas": valores,
            "canales_con_datos": sorted(disponibles),
            "canales_sin_senal": sin_senal,
        }
        claras.pop(etiqueta)
    resumen_espectral: dict = {}
    if _espectral_activa():
        resumen_espectral = _resumen_metricas(metricas)
        for etiqueta, valores in list(claras.items()):
            if _confirma_espectral_por_planitud(
                resumen_espectral.get(etiqueta) or {}
            ):
                continue
            claras.pop(etiqueta)
            dudosas[etiqueta] = {
                "senal": "Dudosa: planitud espectral insuficiente",
                "stream": "",
                "bandas": valores,
                "canales_con_datos": sorted(
                    canales_con_datos.get(etiqueta, set())
                ),
                "canales_sin_senal": [],
            }
    solo_p: dict[str, dict] = {}
    s_verificada = bool(_sp_verificar() and s_disponible)
    if s_verificada:
        for etiqueta, valores in list(claras.items()):
            if len(s_confirma.get(etiqueta, set())) >= SP_MIN_BANDAS:
                continue
            solo_p[etiqueta] = {
                "bandas": valores,
                "s_bandas": sorted(s_bandas.get(etiqueta, set())),
                "motivo": (
                    "Sin S consistente"
                    if s_bandas.get(etiqueta)
                    else "Sin detección de S"
                ),
            }
            claras.pop(etiqueta)
    if _espectral_activa():
        for etiqueta, info in list(solo_p.items()):
            resumen = resumen_espectral.get(etiqueta) or {}
            if _rescata_s_espectral(resumen):
                claras[etiqueta] = sorted(
                    set(info.get("bandas") or [])
                    | set(s_bandas.get(etiqueta, set()))
                )
                solo_p.pop(etiqueta)
            elif not _confirma_fase_espectral(resumen, "p"):
                solo_p.pop(etiqueta)
                dudosas[etiqueta] = {
                    "senal": "Dudosa: no identificable",
                    "stream": "",
                    "bandas": info.get("bandas") or [],
                    "canales_con_datos": sorted(
                        canales_con_datos.get(etiqueta, set())
                    ),
                    "canales_sin_senal": [],
                }
    solo_s: dict[str, dict] = {}
    if s_verificada:
        for etiqueta, valores in s_confirma.items():
            if len(valores) < SP_MIN_BANDAS:
                continue
            if (
                etiqueta in claras
                or etiqueta in dudosas
                or etiqueta in solo_p
            ):
                continue
            solo_s[etiqueta] = {
                "bandas": sorted(valores),
                "motivo": "S sin P consistente",
            }
    if _espectral_activa():
        for etiqueta, info in list(solo_s.items()):
            resumen = resumen_espectral.get(etiqueta) or {}
            if _rescata_p_espectral(resumen):
                claras[etiqueta] = sorted(
                    set(info.get("bandas") or [])
                    | set(bandas.get(etiqueta, set()))
                )
                solo_s.pop(etiqueta)
            elif not _confirma_fase_espectral(resumen, "s"):
                solo_s.pop(etiqueta)
                dudosas[etiqueta] = {
                    "senal": "Dudosa: no identificable",
                    "stream": "",
                    "bandas": info.get("bandas") or [],
                    "canales_con_datos": sorted(
                        canales_con_datos.get(etiqueta, set())
                    ),
                    "canales_sin_senal": [],
                }
    if _espectral_activa():
        for etiqueta, valores in list(claras.items()):
            if _confirma_p_s_espectral(
                resumen_espectral.get(etiqueta) or {}
            ):
                continue
            claras.pop(etiqueta)
            dudosas[etiqueta] = {
                "senal": "Dudosa: no identificable",
                "stream": "",
                "bandas": valores,
                "canales_con_datos": sorted(
                    canales_con_datos.get(etiqueta, set())
                ),
                "canales_sin_senal": [],
            }
    debiles_final = {
        etiqueta: sorted(valores)
        for etiqueta, valores in debiles.items()
        if len(valores) >= MIN_BANDAS
        and etiqueta not in claras
        and etiqueta not in dudosas
        and etiqueta not in solo_p
        and etiqueta not in solo_s
    }
    distancias = {
        candidato["etiqueta"]: candidato.get("distance_km")
        for candidato in candidatos
    }
    origenes = {
        candidato["etiqueta"]: candidato.get("origen") or "sin_picar"
        for candidato in candidatos
    }
    origenes_detalle: dict[str, dict] = {}
    for candidato in candidatos:
        etiqueta = _texto(candidato.get("etiqueta"))
        if not etiqueta:
            continue
        info = origenes_detalle.setdefault(
            etiqueta,
            {
                "origen": _texto(candidato.get("origen")) or "sin_picar",
                "pick_status": "",
                "pick_method": "",
                "pick_author": "",
            },
        )
        if _texto(candidato.get("origen")) == "no_usada":
            info["origen"] = "no_usada"
        for campo in ("pick_status", "pick_method", "pick_author"):
            valor = _texto(candidato.get(campo))
            if valor and not info[campo]:
                info[campo] = valor
    if referencia:
        etiqueta_referencia = _texto(referencia.get("station"))
        if not etiqueta_referencia:
            partes = _texto(referencia.get("stream")).split(".")
            if len(partes) >= 2:
                etiqueta_referencia = _etiqueta(partes[0], partes[1])
        if etiqueta_referencia:
            distancias.setdefault(
                etiqueta_referencia, referencia.get("distance_km")
            )
            origenes.setdefault(etiqueta_referencia, "referencia")
    return {
        "senal_n": len(claras),
        "senal_estaciones": "; ".join(
            f"{etiqueta} ({','.join(valores)})"
            for etiqueta, valores in sorted(claras.items())
        ),
        "senal_estado": (
            "analizado"
            if con_datos
            else ("sin_datos" if candidatos else "sin_candidatas")
        ),
        "detalle": {
            "candidatas": len(candidatos),
            "candidatas_labels": sorted(
                {candidato["etiqueta"] for candidato in candidatos}
            ),
            "claras": {
                etiqueta: valores
                for etiqueta, valores in sorted(claras.items())
            },
            "dudosas": {
                etiqueta: valores
                for etiqueta, valores in sorted(dudosas.items())
            },
            "debiles": {
                etiqueta: valores
                for etiqueta, valores in sorted(debiles_final.items())
            },
            "solo_p": {
                etiqueta: valores
                for etiqueta, valores in sorted(solo_p.items())
            },
            "solo_s": {
                etiqueta: valores
                for etiqueta, valores in sorted(solo_s.items())
            },
            "s_verificada": s_verificada,
            "distancias": {
                etiqueta: valor
                for etiqueta, valor in distancias.items()
                if etiqueta
            },
            "origenes": {
                etiqueta: valor
                for etiqueta, valor in origenes.items()
                if etiqueta
            },
            "origenes_detalle": origenes_detalle,
            "referencia": (
                _texto((referencia or {}).get("stream"))
                if referencia
                else ""
            ),
            "metricas": metricas,
        },
    }


def analizar_evento(
    evento: dict,
    detalle: list[dict],
    arribos: list[dict],
    *,
    max_candidatas: int | None = None,
    correlacionar_fn=None,
    progreso=None,
) -> dict:
    correlacionar = correlacionar_fn or availability.correlacionar
    max_candidatas = _max_candidatas(max_candidatas)

    def avisar(fase: str, paso: int = 0, total: int | None = None):
        if progreso is None:
            return
        try:
            progreso(fase, paso, total)
        except Exception:  # noqa: BLE001 - el aviso no rompe el análisis
            pass

    picks = _picks_evento(evento, arribos)
    if not picks:
        return {
            "senal_n": 0,
            "senal_estaciones": "",
            "senal_estado": "sin_datos",
            "detalle": {},
        }
    intercepto, pendiente = _ajuste(evento, picks)
    avisar("Preparando las estaciones candidatas…")
    candidatos = _candidatos(
        evento, detalle, intercepto, pendiente, max_candidatas
    )
    if not candidatos:
        return {
            "senal_n": 0,
            "senal_estaciones": "",
            "senal_estado": "sin_candidatas",
            "detalle": {},
        }
    avisar(f"Consultando {len(candidatos)} candidatas…")
    referencias = sorted(
        (
            pick
            for pick in picks
            if _es_vertical(pick.get("stream") or "")
            and pick.get("pick_time")
            and pick.get("distance_km") is not None
        ),
        key=lambda item: item["distance_km"],
    )
    # La referencia debe ser una estación usada en la solución: así las
    # estaciones cercanas picadas pero no usadas quedan como candidatas y se
    # pueden revisar. Si no hay usadas, se cae a las no usadas.
    usadas = [pick for pick in referencias if pick.get("usada")]
    # Una sola referencia basta: la detección P/S se basa en el STA/LTA de
    # cada candidata y más referencias multiplicarían el tiempo de análisis.
    referencias_usadas = (usadas or referencias)[:1]
    ventanas = [("impulsiva", PARAMETROS)]
    if _emergente_activa():
        ventanas.append(("emergente", PARAMETROS_EMERGENTE))
    total_pasos = (
        len(referencias_usadas) * len(BANDAS) * len(ventanas)
    )
    referencias_fallidas = 0
    for indice_ref, referencia in enumerate(referencias_usadas):
        excluidos = {
            referencia["stream"],
        }
        disponibles = [
            candidato
            for candidato in candidatos
            if candidato["stream"] not in excluidos
        ]
        if not disponibles:
            continue
        propio_por_stream = {
            candidato["stream"]: bool(candidato.get("pick_propio"))
            for candidato in disponibles
        }
        respuestas = []
        fallos = 0
        etiqueta_ref = _texto(referencia.get("station")) or _texto(
            referencia.get("stream")
        )
        for indice_banda, banda in enumerate(BANDAS):
            pares: list[tuple[str, dict]] = []
            etiqueta_banda = _etiqueta_banda(banda)
            for indice_ventana, (nombre, parametros) in enumerate(
                ventanas
            ):
                paso = (
                    indice_ref * len(BANDAS) * len(ventanas)
                    + indice_banda * len(ventanas)
                    + indice_ventana
                )
                fase = (
                    f"Referencia {indice_ref + 1}/"
                    f"{len(referencias_usadas)}: {etiqueta_ref} · "
                    f"banda {indice_banda + 1}/{len(BANDAS)}: "
                    f"{etiqueta_banda} Hz · {nombre}"
                )
                avisar(fase, paso, total_pasos)
                respuestas_ventana = 0
                if nombre == "impulsiva":
                    for after, grupo in _agrupar_p_after(disponibles):
                        parametros_grupo = {
                            **parametros,
                            "sta_lta_before_s": P_BEFORE_S,
                            "sta_lta_after_s": float(after),
                        }
                        payload = _payload(
                            referencia,
                            grupo,
                            banda,
                            parametros_grupo,
                        )
                        try:
                            respuesta = correlacionar(payload)
                        except availability.AvailabilityError:
                            continue
                        pares.append((nombre, respuesta))
                        respuestas_ventana += 1
                else:
                    payload = _payload(
                        referencia, disponibles, banda, parametros
                    )
                    try:
                        respuesta = correlacionar(payload)
                    except availability.AvailabilityError:
                        respuesta = None
                    if respuesta is not None:
                        pares.append((nombre, respuesta))
                        respuestas_ventana += 1
                if respuestas_ventana:
                    avisar(f"{fase} · lista", paso + 1, total_pasos)
                else:
                    fallos += 1
                    avisar(
                        f"{fase} · sin datos", paso + 1, total_pasos
                    )
            if pares:
                respuestas.append(
                    (
                        banda,
                        _fusionar_respuestas(pares, propio_por_stream),
                    )
                )
        if respuestas:
            avisar("Combinando los resultados…", total_pasos, total_pasos)
            return _combinar(respuestas, disponibles, referencia)
        if fallos == len(BANDAS) * len(ventanas):
            referencias_fallidas += 1
    if referencias_usadas and referencias_fallidas == len(referencias_usadas):
        raise availability.AvailabilityError(
            "No se pudo consultar el servicio de correlación."
        )
    return {
        "senal_n": 0,
        "senal_estaciones": "",
        "senal_estado": "sin_datos",
        "detalle": {},
    }


def _seleccionar(
    filas: list[dict],
    event_ids: set[str] | None,
    max_eventos: int,
    forzar: bool,
    resultados: dict[tuple[str, str], object] | None = None,
) -> list[dict]:
    if max_eventos <= 0:
        return []
    resultados = resultados or {}
    seleccionadas = []
    for fila in filas:
        if int(fila.get("total_n") or 0) <= 0:
            continue
        if event_ids is not None and fila.get("evento") not in event_ids:
            continue
        if not forzar:
            if fila.get("senal_estado") in ESTADOS_TERMINALES:
                continue
            clave = (
                _texto(fila.get("evento")),
                huella_fila(fila),
            )
            if clave in resultados:
                continue
        seleccionadas.append(fila)
        if len(seleccionadas) >= max_eventos:
            break
    return seleccionadas


def analizar(
    workspace: Path,
    fuente: str,
    *,
    event_ids: set[str] | None = None,
    max_eventos: int = MAX_EVENTOS,
    max_candidatas: int | None = None,
    forzar: bool = False,
    correlacionar_fn=None,
    progreso=None,
    progreso_fase=None,
    radio_km: float | None = None,
) -> dict:
    """Analiza la señal de las candidatas pendientes del reporte."""
    workspace = Path(workspace)
    max_candidatas = _max_candidatas(max_candidatas)
    if event_ids is not None:
        event_ids = {
            _texto(item) for item in event_ids if _texto(item)
        }
    filas = picks_coverage.leer(workspace, fuente)
    resultados = mapa_resultados(fuente, filas)
    seleccionadas = _seleccionar(
        filas, event_ids, max_eventos, forzar, resultados
    )
    if not seleccionadas:
        return {
            "eventos": 0,
            "con_senal": 0,
            "sin_senal": 0,
            "sin_datos": 0,
            "debiles": 0,
            "solo_p": 0,
            "solo_s": 0,
            "errores": 0,
        }
    eventos = {
        _texto(evento.get("event_id")): evento
        for evento in canonical.leer_canonico(workspace, fuente)
    }
    arribos: dict[str, list[dict]] = defaultdict(list)
    for arribo in canonical.leer_arribos(workspace, fuente):
        event_id = _texto(arribo.get("event_id"))
        if event_id:
            arribos[event_id].append(arribo)
    sin_arribos_por_evento: dict[str, list[dict]] = defaultdict(list)
    if radio_km is not None:
        for estacion in canonical.leer_estaciones_sin_arribos(
            workspace, fuente
        ):
            event_id = _texto(estacion.get("event_id"))
            if event_id:
                sin_arribos_por_evento[event_id].append(estacion)
    procesados = 0
    con_senal = 0
    sin_senal = 0
    sin_datos = 0
    debiles = 0
    solo_p = 0
    solo_s = 0
    errores = 0
    cambios: dict[str, dict] = {}
    total_seleccionados = len(seleccionadas)
    for indice, fila in enumerate(seleccionadas, start=1):
        event_id = _texto(fila.get("evento"))
        if progreso is not None:
            progreso(indice, total_seleccionados, event_id)
        evento = eventos.get(event_id)
        if evento is None:
            continue
        detalle = detalle_ampliado(
            evento,
            fila.get("detalle") or [],
            arribos.get(event_id, []),
            sin_arribos_por_evento.get(event_id, []),
            radio_km,
        )
        max_evento = max_candidatas
        if radio_km is not None:
            max_evento = max(max_candidatas, len(detalle))

        def avisar_fase(fase, paso=0, total_pasos=None):
            if progreso_fase is None:
                return
            try:
                progreso_fase(
                    indice,
                    total_seleccionados,
                    event_id,
                    fase,
                    paso,
                    total_pasos,
                )
            except Exception:  # noqa: BLE001 - el aviso no rompe el lote
                pass

        try:
            resultado = analizar_evento(
                evento,
                detalle,
                arribos.get(event_id, []),
                max_candidatas=max_evento,
                correlacionar_fn=correlacionar_fn,
                progreso=avisar_fase,
            )
        except availability.AvailabilityError:
            # No se marca el evento: queda pendiente para reintentar.
            errores += 1
            continue
        guardar_resultado(fuente, fila, resultado)
        cambios[event_id] = {
            "senal_n": resultado["senal_n"],
            "senal_estaciones": resultado["senal_estaciones"],
            "senal_estado": resultado["senal_estado"],
            "senal_actualizado": iso_utc(datetime.now(UTC)),
        }
        procesados += 1
        if resultado["senal_estado"] == "sin_datos":
            sin_datos += 1
        elif resultado["senal_n"]:
            con_senal += 1
        elif (resultado.get("detalle") or {}).get("solo_p"):
            solo_p += 1
        elif (resultado.get("detalle") or {}).get("solo_s"):
            solo_s += 1
        elif (resultado.get("detalle") or {}).get("debiles"):
            debiles += 1
        else:
            sin_senal += 1
    if cambios:
        picks_coverage.actualizar_senales(workspace, fuente, cambios)
    completar_reporte(workspace, fuente)
    return {
        "eventos": procesados,
        "con_senal": con_senal,
        "sin_senal": sin_senal,
        "sin_datos": sin_datos,
        "debiles": debiles,
        "solo_p": solo_p,
        "solo_s": solo_s,
        "errores": errores,
        "actualizado": iso_utc(datetime.now(UTC)),
    }


def _resumen_metricas(metricas) -> dict:
    """Mejor P vertical y mejor S por estación, para el popover y la tabla."""
    if not isinstance(metricas, dict):
        return {}
    acumulado: dict[str, dict] = {}
    for stream, bandas in metricas.items():
        if not isinstance(bandas, dict):
            continue
        partes = _texto(stream).split(".")
        if len(partes) < 2:
            continue
        etiqueta = _etiqueta(partes[0], partes[1])
        canal = partes[3] if len(partes) >= 4 else _texto(stream)
        registro = acumulado.setdefault(
            etiqueta,
            {
                "cc_max": None,
                "lag_s": None,
                "sta_lta_max": None,
                "s_sta_lta_max": None,
                "s_p_observado_s": None,
                "s_p_esperado_s": None,
                "s_p_diferencia_s": None,
                "s_banda": "",
                "motivo": "",
                "banda": "",
                "p_canal": "",
                "p_banda": "",
                "p_componente": "",
                "p_ventana": "",
                "p_cc_max": None,
                "p_lag_s": None,
                "p_sta_lta_max": None,
                "s_canal": "",
                "s_componente": "",
                "s_ventana": "",
                "p_espectral_snr_db": None,
                "p_espectral_entropia": None,
                "p_espectral_planitud": None,
                "p_espectral_frecuencia_hz": None,
                "p_espectral_ancho_banda_hz": None,
                "p_espectral_concentracion": None,
                "p_espectral_pendiente_espectral": None,
                "p_espectral_kurtosis": None,
                "p_espectral_crest_factor": None,
                "p_espectral_banda": "",
                "p_vertical_max": None,
                "p_vertical_median": None,
                "p_vertical_pos": 0,
                "p_vertical_n": 0,
                "p_horizontal_max": None,
                "p_horizontal_median": None,
                "p_horizontal_pos": 0,
                "p_horizontal_n": 0,
                "s_espectral_snr_db": None,
                "s_espectral_entropia": None,
                "s_espectral_planitud": None,
                "s_espectral_frecuencia_hz": None,
                "s_espectral_ancho_banda_hz": None,
                "s_espectral_concentracion": None,
                "s_espectral_pendiente_espectral": None,
                "s_espectral_kurtosis": None,
                "s_espectral_crest_factor": None,
                "s_espectral_banda": "",
                "s_vertical_max": None,
                "s_vertical_median": None,
                "s_vertical_pos": 0,
                "s_vertical_n": 0,
                "s_horizontal_max": None,
                "s_horizontal_median": None,
                "s_horizontal_pos": 0,
                "s_horizontal_n": 0,
                "p_planitud_min": None,
                "p_planitud_median": None,
                "s_planitud_min": None,
                "s_planitud_median": None,
                "ruido_planitud_min": None,
                "ruido_planitud_median": None,
                "ruido_entropia_median": None,
                "ruido_concentracion_median": None,
                "ruido_pendiente_espectral_median": None,
                "ruido_potencia_max": None,
                "ruido_potencia_median": None,
                "componentes_p_pos": 0,
                "componentes_s_pos": 0,
                "coherencia_ref": None,
                "similitud_espectral_ref": None,
                "coherencia_multitaper_ref": None,
                "correlacion_envolvente_ref": None,
                "_espectral_p": [],
                "_espectral_s": [],
                "_coherencias": [],
                "_coherencias_mt": [],
                "_similitudes": [],
                "_envolventes": [],
                "_p_vertical_snr": [],
                "_p_horizontal_snr": [],
                "_s_vertical_snr": [],
                "_s_horizontal_snr": [],
                "_p_planitud": [],
                "_s_planitud": [],
                "_ruido_planitud": [],
                "_ruido_entropia": [],
                "_ruido_concentracion": [],
                "_ruido_pendiente_espectral": [],
                "_ruido_potencia": [],
            },
        )
        for banda, info in bandas.items():
            if not isinstance(info, dict):
                continue
            componente = _texto(info.get("componente"))
            if componente not in ("vertical", "horizontal"):
                componente = (
                    "horizontal" if _es_horizontal(stream) else "vertical"
                )
            cc = _numero(info.get("cc_max"))
            lag = _numero(info.get("lag_s"))
            sta = _numero(info.get("sta_lta_max"))
            s_sta = _numero(info.get("s_sta_lta_max"))
            if cc is not None and (
                registro["cc_max"] is None or cc > registro["cc_max"]
            ):
                registro["cc_max"] = cc
                registro["lag_s"] = lag
                registro["motivo"] = _texto(info.get("motivo"))
                registro["banda"] = _texto(banda)
            # La P se acredita en el componente con mayor STA/LTA; los
            # verticales tienen prioridad en caso de empate. Así la tabla
            # muestra la evidencia horizontal cuando es el único respaldo.
            if sta is not None and (
                registro["p_sta_lta_max"] is None
                or sta > registro["p_sta_lta_max"]
                or (
                    sta == registro["p_sta_lta_max"]
                    and componente == "vertical"
                    and registro["p_componente"] != "vertical"
                )
            ):
                registro["p_sta_lta_max"] = sta
                registro["p_canal"] = canal
                registro["p_banda"] = _texto(banda)
                registro["p_componente"] = componente
                registro["p_ventana"] = _texto(info.get("ventana_p"))
                registro["p_cc_max"] = cc
                registro["p_lag_s"] = lag
            # La S puede venir de horizontales (preferidas) o del vertical.
            if s_sta is not None and (
                registro["s_sta_lta_max"] is None
                or s_sta > registro["s_sta_lta_max"]
            ):
                registro["s_sta_lta_max"] = s_sta
                registro["s_p_observado_s"] = _numero(
                    info.get("s_p_observado_s")
                )
                registro["s_p_esperado_s"] = _numero(
                    info.get("s_p_esperado_s")
                )
                registro["s_banda"] = _texto(banda)
                registro["s_canal"] = canal
                registro["s_componente"] = componente
                registro["s_ventana"] = _texto(info.get("ventana_s"))
            espectral = info.get("espectral")
            if isinstance(espectral, dict):
                p_snr = _numero(espectral.get("p_snr_db"))
                if p_snr is not None:
                    registro["_espectral_p"].append(
                        (p_snr, _texto(banda), espectral)
                    )
                s_snr = _numero(espectral.get("s_snr_db"))
                if s_snr is not None:
                    registro["_espectral_s"].append(
                        (s_snr, _texto(banda), espectral)
                    )
                if p_snr is not None:
                    if componente == "vertical":
                        registro["_p_vertical_snr"].append(p_snr)
                    else:
                        registro["_p_horizontal_snr"].append(p_snr)
                if s_snr is not None:
                    if componente == "vertical":
                        registro["_s_vertical_snr"].append(s_snr)
                    else:
                        registro["_s_horizontal_snr"].append(s_snr)
                planitud_p = _numero(espectral.get("p_planitud"))
                if planitud_p is not None:
                    registro["_p_planitud"].append(planitud_p)
                planitud_s = _numero(espectral.get("s_planitud"))
                if planitud_s is not None:
                    registro["_s_planitud"].append(planitud_s)
                for campo, clave in (
                    ("ruido_planitud", "_ruido_planitud"),
                    ("ruido_entropia", "_ruido_entropia"),
                    ("ruido_concentracion", "_ruido_concentracion"),
                    (
                        "ruido_pendiente_espectral",
                        "_ruido_pendiente_espectral",
                    ),
                    ("ruido_potencia", "_ruido_potencia"),
                ):
                    valor = _numero(espectral.get(campo))
                    if valor is not None:
                        registro[clave].append(valor)
                coherencia = _numero(espectral.get("coherencia_ref"))
                if coherencia is not None:
                    registro["_coherencias"].append(coherencia)
                coherencia_mt = _numero(
                    espectral.get("coherencia_multitaper_ref")
                )
                if coherencia_mt is not None:
                    registro["_coherencias_mt"].append(coherencia_mt)
                similitud = _numero(
                    espectral.get("similitud_espectral_ref")
                )
                if similitud is not None:
                    registro["_similitudes"].append(similitud)
                envolvente = _numero(
                    espectral.get("correlacion_envolvente_ref")
                )
                if envolvente is not None:
                    registro["_envolventes"].append(envolvente)

    def _mediana(valores):
        if not valores:
            return None
        ordenados = sorted(valores)
        return ordenados[len(ordenados) // 2]

    def _resumir_espectral(registro, lado):
        lista = registro.pop(f"_espectral_{lado}", [])
        if not lista:
            return
        lista.sort(key=lambda item: item[0])
        snr, banda, espectral = lista[len(lista) // 2]
        registro[f"{lado}_espectral_snr_db"] = snr
        registro[f"{lado}_espectral_banda"] = banda
        registro[f"{lado}_espectral_entropia"] = _numero(
            espectral.get(f"{lado}_entropia")
        )
        registro[f"{lado}_espectral_planitud"] = _numero(
            espectral.get(f"{lado}_planitud")
        )
        registro[f"{lado}_espectral_frecuencia_hz"] = _numero(
            espectral.get(f"{lado}_frecuencia_dominante_hz")
        )
        registro[f"{lado}_espectral_ancho_banda_hz"] = _numero(
            espectral.get(f"{lado}_ancho_banda_hz")
        )
        registro[f"{lado}_espectral_concentracion"] = _numero(
            espectral.get(f"{lado}_concentracion")
        )
        registro[f"{lado}_espectral_pendiente_espectral"] = _numero(
            espectral.get(f"{lado}_pendiente_espectral")
        )
        registro[f"{lado}_espectral_kurtosis"] = _numero(
            espectral.get(f"{lado}_kurtosis")
        )
        registro[f"{lado}_espectral_crest_factor"] = _numero(
            espectral.get(f"{lado}_crest_factor")
        )

    for registro in acumulado.values():
        _resumir_espectral(registro, "p")
        _resumir_espectral(registro, "s")
        registro["coherencia_ref"] = _mediana(
            registro.pop("_coherencias", [])
        )
        registro["similitud_espectral_ref"] = _mediana(
            registro.pop("_similitudes", [])
        )
        registro["coherencia_multitaper_ref"] = _mediana(
            registro.pop("_coherencias_mt", [])
        )
        registro["correlacion_envolvente_ref"] = _mediana(
            registro.pop("_envolventes", [])
        )
        for lado, lista in (
            ("p_vertical", registro.pop("_p_vertical_snr", [])),
            ("p_horizontal", registro.pop("_p_horizontal_snr", [])),
            ("s_vertical", registro.pop("_s_vertical_snr", [])),
            ("s_horizontal", registro.pop("_s_horizontal_snr", [])),
        ):
            if lista:
                registro[f"{lado}_max"] = max(lista)
                registro[f"{lado}_median"] = _mediana(lista)
                registro[f"{lado}_pos"] = sum(1 for x in lista if x > 0)
                registro[f"{lado}_n"] = len(lista)
        for lado, clave in (("p", "_p_planitud"), ("s", "_s_planitud")):
            lista = registro.pop(clave, [])
            if lista:
                registro[f"{lado}_planitud_min"] = min(lista)
                registro[f"{lado}_planitud_median"] = _mediana(lista)
        ruido_planitud = registro.pop("_ruido_planitud", [])
        if ruido_planitud:
            registro["ruido_planitud_min"] = min(ruido_planitud)
            registro["ruido_planitud_median"] = _mediana(ruido_planitud)
        ruido_potencia = registro.pop("_ruido_potencia", [])
        if ruido_potencia:
            registro["ruido_potencia_max"] = max(ruido_potencia)
            registro["ruido_potencia_median"] = _mediana(ruido_potencia)
        for campo, clave in (
            ("ruido_entropia_median", "_ruido_entropia"),
            ("ruido_concentracion_median", "_ruido_concentracion"),
            (
                "ruido_pendiente_espectral_median",
                "_ruido_pendiente_espectral",
            ),
        ):
            lista = registro.pop(clave, [])
            if lista:
                registro[campo] = _mediana(lista)
        registro["componentes_p_pos"] = int(
            registro.get("p_vertical_pos", 0) > 0
        ) + int(registro.get("p_horizontal_pos", 0) > 0)
        registro["componentes_s_pos"] = int(
            registro.get("s_vertical_pos", 0) > 0
        ) + int(registro.get("s_horizontal_pos", 0) > 0)
        registro["sta_lta_max"] = registro["p_sta_lta_max"]
        for clave in ("cc_max", "p_cc_max"):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 3)
        for clave in ("lag_s", "p_lag_s"):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 2)
        for clave in ("sta_lta_max", "p_sta_lta_max", "s_sta_lta_max"):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 1)
        for clave in ("s_p_observado_s", "s_p_esperado_s"):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 1)
        for clave in (
            "p_espectral_snr_db",
            "s_espectral_snr_db",
            "coherencia_ref",
            "similitud_espectral_ref",
            "coherencia_multitaper_ref",
            "correlacion_envolvente_ref",
            "p_vertical_max",
            "p_vertical_median",
            "p_horizontal_max",
            "p_horizontal_median",
            "s_vertical_max",
            "s_vertical_median",
            "s_horizontal_max",
            "s_horizontal_median",
        ):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 2)
        for clave in (
            "p_planitud_min",
            "p_planitud_median",
            "s_planitud_min",
            "s_planitud_median",
            "ruido_planitud_min",
            "ruido_planitud_median",
        ):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 3)
        for clave in (
            "p_espectral_entropia",
            "p_espectral_planitud",
            "p_espectral_concentracion",
            "s_espectral_entropia",
            "s_espectral_planitud",
            "s_espectral_concentracion",
            "ruido_entropia_median",
            "ruido_concentracion_median",
        ):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 3)
        for clave in (
            "p_espectral_pendiente_espectral",
            "p_espectral_kurtosis",
            "p_espectral_crest_factor",
            "s_espectral_pendiente_espectral",
            "s_espectral_kurtosis",
            "s_espectral_crest_factor",
            "ruido_pendiente_espectral_median",
        ):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 3)
        for clave in ("ruido_potencia_max", "ruido_potencia_median"):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 6)
        for clave in (
            "p_espectral_frecuencia_hz",
            "p_espectral_ancho_banda_hz",
            "s_espectral_frecuencia_hz",
            "s_espectral_ancho_banda_hz",
        ):
            if registro[clave] is not None:
                registro[clave] = round(float(registro[clave]), 2)
        if (
            registro["s_p_observado_s"] is not None
            and registro["s_p_esperado_s"] is not None
        ):
            registro["s_p_diferencia_s"] = round(
                registro["s_p_observado_s"]
                - registro["s_p_esperado_s"],
                1,
            )
    return acumulado


def detalle_ui(detalle) -> dict:
    """Resumen del detalle de señal para la interfaz, sin métricas crudas."""
    if isinstance(detalle, str):
        try:
            detalle = json.loads(detalle)
        except (TypeError, ValueError):
            return {}
    if not isinstance(detalle, dict):
        return {}
    return {
        "referencia": _texto(detalle.get("referencia")),
        "claras": detalle.get("claras") or {},
        "dudosas": detalle.get("dudosas") or {},
        "debiles": detalle.get("debiles") or {},
        "solo_p": detalle.get("solo_p") or {},
        "solo_s": detalle.get("solo_s") or {},
        "s_verificada": bool(detalle.get("s_verificada")),
        "distancias": detalle.get("distancias") or {},
        "origenes": detalle.get("origenes") or {},
        "origenes_detalle": detalle.get("origenes_detalle") or {},
        "metricas": _resumen_metricas(detalle.get("metricas")),
    }


def _formatear_origen_senal(origen: str, meta: dict | None) -> str:
    base = {
        "no_usada": "Picada no usada",
        "sin_picar": "Sin picar",
        "referencia": "Referencia",
    }.get(origen, "—")
    if origen != "no_usada":
        return base
    datos = meta if isinstance(meta, dict) else {}
    estado = _texto(datos.get("pick_status")).lower()
    metodo = _texto(datos.get("pick_method"))
    etiqueta = {
        "automatic": "Automática",
        "automatica": "Automática",
        "automática": "Automática",
        "auto": "Automática",
        "manual": "Manual",
    }.get(estado, estado.capitalize() if estado else "")
    if etiqueta:
        base = f"{base} · {etiqueta}"
        if metodo:
            base = f"{base} ({metodo})"
    return base


def _titulo_origen_senal(origen: str, meta: dict | None) -> str:
    if origen != "no_usada" or not isinstance(meta, dict):
        return ""
    partes = []
    estado = _texto(meta.get("pick_status"))
    if estado:
        partes.append(f"Tipo de pick: {estado}")
    metodo = _texto(meta.get("pick_method"))
    if metodo:
        partes.append(f"Método: {metodo}")
    autor = _texto(meta.get("pick_author"))
    if autor:
        partes.append(f"Autor: {autor}")
    return " · ".join(partes)


def _ruido_texto_senal(met: dict) -> str:
    planitud = _numero(met.get("ruido_planitud_median"))
    entropia = _numero(met.get("ruido_entropia_median"))
    if planitud is None and entropia is None:
        return "—"
    partes = []
    if planitud is not None:
        partes.append(f"plan. {planitud:.2f}")
    if entropia is not None:
        partes.append(f"ent. {entropia:.2f}")
    return " · ".join(partes)


def _ruido_titulo_senal(met: dict) -> str:
    partes = []
    for etiqueta, clave in (
        ("Planitud", "ruido_planitud_median"),
        ("Entropía", "ruido_entropia_median"),
        ("Concentración", "ruido_concentracion_median"),
        ("Pendiente", "ruido_pendiente_espectral_median"),
    ):
        valor = _numero(met.get(clave))
        if valor is not None:
            partes.append(f"{etiqueta} {valor:.2f}")
    for etiqueta, clave in (
        ("Potencia mediana", "ruido_potencia_median"),
        ("Potencia máxima", "ruido_potencia_max"),
    ):
        valor = _numero(met.get(clave))
        if valor is not None:
            partes.append(f"{etiqueta} {valor:.4g}")
    if not partes:
        return ""
    return "Diagnóstico de ruido · " + " · ".join(partes)


def filas_senal(detalle) -> list[dict]:
    """Estaciones con señal, listas para la tabla desplegable del detalle."""
    resumen = detalle_ui(detalle)
    if not resumen:
        return []
    claras = resumen.get("claras") or {}
    dudosas = resumen.get("dudosas") or {}
    debiles = resumen.get("debiles") or {}
    solo_p = resumen.get("solo_p") or {}
    solo_s = resumen.get("solo_s") or {}
    distancias = resumen.get("distancias") or {}
    origenes = resumen.get("origenes") or {}
    origenes_detalle = resumen.get("origenes_detalle") or {}
    metricas = resumen.get("metricas") or {}
    filas = []
    for etiqueta in set(claras) | set(solo_p) | set(solo_s) | set(debiles) | set(dudosas):
        met = metricas.get(etiqueta) or {}
        if etiqueta in claras:
            estado, clase = "P+S", "success"
            bandas = claras[etiqueta]
            motivo = "P y S confirmadas"
        elif etiqueta in solo_p:
            info = solo_p[etiqueta] or {}
            estado, clase = "Solo P", "warning"
            bandas = info.get("bandas") or []
            motivo = info.get("motivo") or "Sin S consistente"
        elif etiqueta in solo_s:
            info = solo_s[etiqueta] or {}
            estado, clase = "Solo S", "info"
            bandas = info.get("bandas") or []
            motivo = info.get("motivo") or "S sin P consistente"
        elif etiqueta in debiles:
            estado, clase = "Débil", "secondary"
            bandas = debiles[etiqueta]
            motivo = "Señal débil"
        else:
            info = dudosas[etiqueta] or {}
            estado, clase = "Dudosa", "warning"
            bandas = info.get("bandas") or []
            motivo = info.get("senal") or "Señal dudosa"
        origen = _texto(origenes.get(etiqueta))
        meta_origen = origenes_detalle.get(etiqueta) or {}
        filas.append(
            {
                "etiqueta": etiqueta,
                "distancia_km": distancias.get(etiqueta),
                "origen": _formatear_origen_senal(origen, meta_origen),
                "origen_titulo": _titulo_origen_senal(
                    origen, meta_origen
                ),
                "ruido_texto": _ruido_texto_senal(met),
                "ruido_titulo": _ruido_titulo_senal(met),
                "bandas": bandas or [],
                "estado": estado,
                "clase": clase,
                "motivo": motivo,
                "p_canal": _texto(met.get("p_canal")),
                "p_banda": _texto(met.get("p_banda")),
                "p_ventana": _texto(met.get("p_ventana")),
                "p_cc_max": met.get("p_cc_max"),
                "p_sta_lta_max": met.get("p_sta_lta_max"),
                "p_lag_s": met.get("p_lag_s"),
                "s_canal": _texto(met.get("s_canal")),
                "s_banda": _texto(met.get("s_banda")),
                "s_ventana": _texto(met.get("s_ventana")),
                "s_sta_lta_max": met.get("s_sta_lta_max"),
                "s_p_observado_s": met.get("s_p_observado_s"),
                "s_p_esperado_s": met.get("s_p_esperado_s"),
                "p_espectral_snr_db": met.get("p_espectral_snr_db"),
                "p_espectral_entropia": met.get("p_espectral_entropia"),
                "p_espectral_planitud": met.get("p_espectral_planitud"),
                "p_espectral_frecuencia_hz": met.get("p_espectral_frecuencia_hz"),
                "p_espectral_ancho_banda_hz": met.get("p_espectral_ancho_banda_hz"),
                "p_espectral_concentracion": met.get("p_espectral_concentracion"),
                "p_espectral_pendiente_espectral": met.get(
                    "p_espectral_pendiente_espectral"
                ),
                "p_espectral_kurtosis": met.get("p_espectral_kurtosis"),
                "p_espectral_crest_factor": met.get(
                    "p_espectral_crest_factor"
                ),
                "p_espectral_banda": _texto(met.get("p_espectral_banda")),
                "s_espectral_snr_db": met.get("s_espectral_snr_db"),
                "s_espectral_entropia": met.get("s_espectral_entropia"),
                "s_espectral_planitud": met.get("s_espectral_planitud"),
                "s_espectral_frecuencia_hz": met.get("s_espectral_frecuencia_hz"),
                "s_espectral_ancho_banda_hz": met.get("s_espectral_ancho_banda_hz"),
                "s_espectral_concentracion": met.get("s_espectral_concentracion"),
                "s_espectral_pendiente_espectral": met.get(
                    "s_espectral_pendiente_espectral"
                ),
                "s_espectral_kurtosis": met.get("s_espectral_kurtosis"),
                "s_espectral_crest_factor": met.get(
                    "s_espectral_crest_factor"
                ),
                "s_espectral_banda": _texto(met.get("s_espectral_banda")),
                "coherencia_ref": met.get("coherencia_ref"),
                "similitud_espectral_ref": met.get("similitud_espectral_ref"),
                "coherencia_multitaper_ref": met.get(
                    "coherencia_multitaper_ref"
                ),
                "correlacion_envolvente_ref": met.get(
                    "correlacion_envolvente_ref"
                ),
                "p_vertical_max": met.get("p_vertical_max"),
                "p_vertical_median": met.get("p_vertical_median"),
                "p_vertical_pos": met.get("p_vertical_pos", 0),
                "p_vertical_n": met.get("p_vertical_n", 0),
                "p_horizontal_max": met.get("p_horizontal_max"),
                "p_horizontal_median": met.get("p_horizontal_median"),
                "p_horizontal_pos": met.get("p_horizontal_pos", 0),
                "p_horizontal_n": met.get("p_horizontal_n", 0),
                "s_vertical_max": met.get("s_vertical_max"),
                "s_vertical_median": met.get("s_vertical_median"),
                "s_vertical_pos": met.get("s_vertical_pos", 0),
                "s_vertical_n": met.get("s_vertical_n", 0),
                "s_horizontal_max": met.get("s_horizontal_max"),
                "s_horizontal_median": met.get("s_horizontal_median"),
                "s_horizontal_pos": met.get("s_horizontal_pos", 0),
                "s_horizontal_n": met.get("s_horizontal_n", 0),
                "p_planitud_min": met.get("p_planitud_min"),
                "p_planitud_median": met.get("p_planitud_median"),
                "s_planitud_min": met.get("s_planitud_min"),
                "s_planitud_median": met.get("s_planitud_median"),
                "ruido_planitud_min": met.get("ruido_planitud_min"),
                "ruido_planitud_median": met.get("ruido_planitud_median"),
                "ruido_entropia_median": met.get(
                    "ruido_entropia_median"
                ),
                "ruido_concentracion_median": met.get(
                    "ruido_concentracion_median"
                ),
                "ruido_pendiente_espectral_median": met.get(
                    "ruido_pendiente_espectral_median"
                ),
                "ruido_potencia_max": met.get("ruido_potencia_max"),
                "ruido_potencia_median": met.get("ruido_potencia_median"),
                "componentes_p_pos": met.get("componentes_p_pos", 0),
                "componentes_s_pos": met.get("componentes_s_pos", 0),
            }
        )
    filas.sort(
        key=lambda fila: (
            fila["distancia_km"] is None,
            fila["distancia_km"] or 0.0,
            fila["etiqueta"],
        )
    )
    return filas


__all__ = [
    "BANDAS",
    "MAX_CANDIDATAS",
    "MAX_EVENTOS",
    "SignalBackupError",
    "analizar",
    "analizar_evento",
    "campos_desde_resultado",
    "completar_reporte",
    "detalle_ampliado",
    "detalle_ui",
    "distancias_canonicas",
    "filas_senal",
    "guardar_resultado",
    "guardar_resumen",
    "huella_fila",
    "huella_regla",
    "importar_reporte",
    "leer_resumen",
    "mapa_resultados",
    "resultado_evento",
    "ruta_resumen",
]
