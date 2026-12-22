"""Comparación del catálogo de referencia con agencias externas.

La comparación sigue el criterio del proyecto base ``revisacatalogosweb``:
las soluciones de EMSC, USGS (NEIC) y GFZ se asocian con el catálogo de
referencia cuando coinciden en tiempo y espacio (``|Δt| ≤ 6 s`` y
``≤ 75 km``). Por cada par se guardan ``Δt``, distancia, ``Δprof`` y
``Δmag``; los desvíos por encima de 3 s, 30 km, 20 km o 0.2, y los tipos de
magnitud distintos, se marcan como fuera de rango.

El módulo no depende de Flask: recibe rutas y callbacks de progreso. La capa
web y Celery lo invocan desde ``app/blueprints/agencies.py`` y
``tasks/agencies.py``.
"""

from __future__ import annotations

import csv
import json
import logging
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests

from ..domain.catalogs import canonical

LOG = logging.getLogger(__name__)

AGENCIAS = {
    "EMSC": {
        "etiqueta": "EMSC",
        "sufijo": "EMSC",
        "url": "http://www.seismicportal.eu/fdsnws/event/1/query?",
        "formato": "emsc",
    },
    "USGS": {
        "etiqueta": "USGS",
        "sufijo": "NEIC",
        "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?",
        "formato": "usgs",
    },
    "GFZ": {
        "etiqueta": "GFZ",
        "sufijo": "GFZ",
        "url": "http://geofon.gfz.de/fdsnws/event/1/query?",
        "formato": "gfz",
    },
}

# Cuadrantes que cubren el territorio continental, el Pacífico Sur Oriental
# (incluida Rapa Nui y la franja subantártica) y el Territorio Antártico.
CUADRANTES = (
    {
        "nombre": "Continental",
        "minlat": -56.0,
        "maxlat": -17.5,
        "minlon": -76.0,
        "maxlon": -66.0,
    },
    {
        "nombre": "Pacífico Sur Oriental",
        "minlat": -60.0,
        "maxlat": -17.5,
        "minlon": -110.0,
        "maxlon": -76.0,
    },
    {
        "nombre": "Territorio Antártico Chileno",
        "minlat": -90.0,
        "maxlat": -56.0,
        "minlon": -90.0,
        "maxlon": -53.0,
    },
)

VENTANA_SEG = 6.0
TOL_KM = 75.0
TOL_MAG = 0.2
UMBRAL_TIEMPO_FLAG = 3.0
UMBRAL_DISTANCIA_FLAG = 30.0
UMBRAL_PROF_FLAG = 20.0
VERSION_ASOCIACION = 1
ESQUEMA_AGENCIAS = 2
MAX_FILAS = 2000
TIMEOUT_SEG = 30

_RADIO_TIERRA_KM = 6371.0088


# ---------------------------------------------------------------------------
# Utilidades numéricas y de fecha
# ---------------------------------------------------------------------------


def _numero(valor) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, bool):
        return None
    try:
        return float(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _texto(valor) -> str:
    return str(valor or "").strip()


def _instante(valor) -> datetime | None:
    if isinstance(valor, datetime):
        instante = valor
    elif isinstance(valor, (int, float)) and not isinstance(valor, bool):
        try:
            instante = datetime.fromtimestamp(float(valor) / 1000.0, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    else:
        texto = _texto(valor).replace("Z", "+00:00")
        if not texto:
            return None
        try:
            instante = datetime.fromisoformat(texto)
        except ValueError:
            instante = None
            for formato in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d %H:%M:%S.%f",
                "%Y-%m-%dT%H:%M:%S.%f",
            ):
                try:
                    instante = datetime.strptime(texto, formato)
                    break
                except ValueError:
                    continue
        if instante is None:
            return None
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=UTC)
    return instante.astimezone(UTC)


def texto_instante(valor) -> str:
    instante = _instante(valor)
    return instante.strftime("%Y-%m-%d %H:%M:%S") if instante else ""


def distancia_km(lat1, lon1, lat2, lon2) -> float | None:
    valores = [_numero(lat1), _numero(lon1), _numero(lat2), _numero(lon2)]
    if any(valor is None for valor in valores):
        return None
    la1, lo1, la2, lo2 = valores
    phi1, phi2 = math.radians(la1), math.radians(la2)
    dphi = math.radians(la2 - la1)
    dlambda = math.radians(lo2 - lo1)
    h = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * _RADIO_TIERRA_KM * math.asin(min(1.0, math.sqrt(h)))


# ---------------------------------------------------------------------------
# Lectura de catálogos
# ---------------------------------------------------------------------------


def ruta_salida(workspace: Path) -> Path:
    return Path(workspace) / "resultados" / "agencias"


def periodo_eventos(workspace: Path, referencia: str) -> tuple[datetime, datetime] | None:
    """Primer y último instante del catálogo de referencia, si tiene datos."""
    instantes = [
        instante
        for instante in (
            _instante(evento.get("event_time"))
            for evento in canonical.leer_canonico(workspace, referencia)
        )
        if instante is not None
    ]
    if not instantes:
        return None
    return min(instantes), max(instantes)


def _percibido(raw: dict) -> str:
    for clave in ("Percep.", "Percibido", "percibido", "percep"):
        valor = _texto(raw.get(clave))
        if valor:
            return valor
    return ""


def _region(raw: dict) -> str:
    for clave in ("Referencia", "referencia", "Region", "region", "Lugar"):
        valor = _texto(raw.get(clave))
        if valor:
            return valor
    return ""


def eventos_referencia(
    workspace: Path,
    referencia: str,
    minmag: float,
) -> list[dict]:
    """Eventos del catálogo de referencia en el contrato interno de la comparación."""
    eventos = []
    for evento in canonical.leer_canonico(workspace, referencia):
        magnitud = _numero(evento.get("magnitude"))
        if magnitud is None or magnitud < minmag:
            continue
        instante = _instante(evento.get("event_time"))
        latitud = _numero(evento.get("latitude"))
        longitud = _numero(evento.get("longitude"))
        if instante is None or latitud is None or longitud is None:
            continue
        raw = evento.get("raw") or {}
        eventos.append(
            {
                "_dt": instante,
                "_lat": latitud,
                "_lon": longitud,
                "evento": _texto(evento.get("event_id")),
                "id_evento_fuente": _texto(evento.get("source_event_id")),
                "fila_catalogo": evento.get("raw_index"),
                "fecha_hora": instante.strftime("%Y-%m-%d %H:%M:%S"),
                "latitud": latitud,
                "longitud": longitud,
                "profundidad_km": _numero(evento.get("depth_km")),
                "magnitud": magnitud,
                "tipo_mag": _texto(evento.get("magnitude_type")),
                "percibido": _percibido(raw),
                "referencia": _region(raw),
                "agencias": [],
            }
        )
    eventos.sort(key=lambda evento: evento["_dt"])
    return eventos


# ---------------------------------------------------------------------------
# Descarga de agencias
# ---------------------------------------------------------------------------


def _parametros(cuadrante: dict, inicio: datetime, fin: datetime, minmag: float):
    return {
        "starttime": inicio.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": fin.strftime("%Y-%m-%dT%H:%M:%S"),
        "minmag": minmag,
        "minlatitude": cuadrante["minlat"],
        "maxlatitude": cuadrante["maxlat"],
        "minlongitude": cuadrante["minlon"],
        "maxlongitude": cuadrante["maxlon"],
    }


def _evento_agencia(
    agencia: str,
    fecha,
    latitud,
    longitud,
    profundidad,
    magnitud,
    tipo_mag,
    referencia,
) -> dict | None:
    instante = _instante(fecha)
    lat = _numero(latitud)
    lon = _numero(longitud)
    if instante is None or lat is None or lon is None:
        return None
    prof = _numero(profundidad)
    mag = _numero(magnitud)
    return {
        "_dt": instante,
        "agencia": agencia,
        "fecha_hora": instante.strftime("%Y-%m-%d %H:%M:%S"),
        "latitud": round(lat, 3),
        "longitud": round(lon, 3),
        "prof": None if prof is None else round(prof, 1),
        "magnitud": None if mag is None else round(mag, 3),
        "tipo_mag": _texto(tipo_mag),
        "referencia": _texto(referencia),
    }


def _consulta_emsc(
    cuadrante: dict, inicio: datetime, fin: datetime, minmag: float
) -> list[dict]:
    parametros = _parametros(cuadrante, inicio, fin, minmag)
    parametros["format"] = "json"
    respuesta = requests.get(
        AGENCIAS["EMSC"]["url"], params=parametros, timeout=TIMEOUT_SEG
    )
    if respuesta.status_code == 204:
        return []
    respuesta.raise_for_status()
    texto = respuesta.text.strip()
    if not texto or texto.startswith("<"):
        return []
    eventos = []
    for feature in respuesta.json().get("features", []):
        props = feature.get("properties") or {}
        instante = _instante(props.get("time"))
        if instante is None:
            continue
        evento = _evento_agencia(
            "EMSC",
            instante,
            props.get("lat"),
            props.get("lon"),
            props.get("depth"),
            props.get("mag"),
            props.get("magtype"),
            props.get("flynn_region", ""),
        )
        if evento is not None:
            eventos.append(evento)
    return eventos


def _consulta_usgs(
    cuadrante: dict, inicio: datetime, fin: datetime, minmag: float
) -> list[dict]:
    parametros = _parametros(cuadrante, inicio, fin, minmag)
    # USGS y GFZ aceptan el día completo; la ventana exacta se filtra después.
    parametros["starttime"] = inicio.strftime("%Y-%m-%d")
    parametros["endtime"] = fin.strftime("%Y-%m-%d")
    parametros["format"] = "geojson"
    respuesta = requests.get(
        AGENCIAS["USGS"]["url"], params=parametros, timeout=TIMEOUT_SEG
    )
    respuesta.raise_for_status()
    eventos = []
    for feature in respuesta.json().get("features", []):
        props = feature.get("properties") or {}
        coordenadas = (feature.get("geometry") or {}).get("coordinates") or []
        if len(coordenadas) < 3:
            continue
        instante = _instante(props.get("time"))
        if instante is None:
            continue
        evento = _evento_agencia(
            "USGS",
            instante,
            coordenadas[1],
            coordenadas[0],
            coordenadas[2],
            props.get("mag"),
            props.get("magType"),
            props.get("place", ""),
        )
        if evento is not None:
            eventos.append(evento)
    return eventos


def _csv_gfz(texto: str) -> list[dict]:
    """Convierte la respuesta de texto de GFZ en filas normalizadas."""
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    if not lineas:
        return []
    cabecera = lineas[0].lstrip("#").strip()
    cuerpo = [linea for linea in lineas[1:] if not linea.startswith("#")]
    if not cuerpo:
        return []
    lector = csv.reader([cabecera, *cuerpo], delimiter="|")
    filas = list(lector)
    if not filas:
        return []
    cabecera = [columna.strip() for columna in filas[0]]
    indice = {nombre.lower(): posicion for posicion, nombre in enumerate(cabecera)}

    def _campo(fila: list[str], *nombres: str, posicion: int) -> str:
        for nombre in nombres:
            ubicacion = indice.get(nombre.lower())
            if ubicacion is not None and ubicacion < len(fila):
                return fila[ubicacion]
        return fila[posicion] if posicion < len(fila) else ""

    eventos = []
    for fila in filas[1:]:
        if len(fila) < 14:
            continue
        instante = _instante(_campo(fila, "time", "fecha_hora", posicion=1))
        if instante is None:
            continue
        evento = _evento_agencia(
            "GFZ",
            instante,
            _campo(fila, "latitude", "latitud", posicion=2),
            _campo(fila, "longitude", "longitud", posicion=3),
            _campo(fila, "depth", "prof", posicion=4),
            _campo(fila, "magnitude", "mag", posicion=10),
            _campo(fila, "magtype", "tipo_mag", posicion=9),
            _campo(fila, "regionname", "referencia", posicion=12),
        )
        if evento is not None:
            eventos.append(evento)
    return eventos


def _consulta_gfz(
    cuadrante: dict, inicio: datetime, fin: datetime, minmag: float
) -> list[dict]:
    parametros = _parametros(cuadrante, inicio, fin, minmag)
    parametros["starttime"] = inicio.strftime("%Y-%m-%d")
    parametros["endtime"] = fin.strftime("%Y-%m-%d")
    parametros["format"] = "text"
    respuesta = requests.get(
        AGENCIAS["GFZ"]["url"], params=parametros, timeout=TIMEOUT_SEG
    )
    respuesta.raise_for_status()
    return _csv_gfz(respuesta.text)


_CONSULTAS = {
    "emsc": _consulta_emsc,
    "usgs": _consulta_usgs,
    "gfz": _consulta_gfz,
}


def _deduplicar(eventos: list[dict]) -> list[dict]:
    vistos = set()
    salida = []
    for evento in eventos:
        clave = (
            evento["agencia"],
            evento["fecha_hora"],
            evento["latitud"],
            evento["longitud"],
            evento["prof"],
            evento["magnitud"],
            evento["tipo_mag"],
            evento["referencia"],
        )
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(evento)
    return salida


def _en_ventana(evento: dict, inicio: datetime, fin: datetime) -> bool:
    margen = timedelta(seconds=VENTANA_SEG)
    return inicio - margen <= evento["_dt"] <= fin + margen


def _escribir_csv(ruta: Path, encabezados: list[str], filas: list[list]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(encabezados)
        escritor.writerows(filas)


def _csv_consulta(eventos: list[dict]) -> tuple[list[str], list[list]]:
    encabezados = [
        "id",
        "Fecha_Hora",
        "Latitud",
        "Longitud",
        "Prof.",
        "Mag.",
        "Tipo Mag.",
        "Referencia",
        "Agencia",
    ]
    filas = [
        [
            indice,
            evento["fecha_hora"],
            evento["latitud"],
            evento["longitud"],
            "" if evento["prof"] is None else evento["prof"],
            "" if evento["magnitud"] is None else evento["magnitud"],
            evento["tipo_mag"],
            evento["referencia"],
            evento["agencia"],
        ]
        for indice, evento in enumerate(eventos, start=1)
    ]
    return encabezados, filas


def descargar(
    workspace: Path,
    agencias: list[str] | tuple[str, ...],
    inicio: datetime,
    fin: datetime,
    minmag: float,
    *,
    progreso=None,
) -> dict:
    """Consulta las agencias y deja los CSV crudos normalizados en el workspace."""
    agencias = [agencia for agencia in agencias if agencia in AGENCIAS]
    salida = ruta_salida(workspace)
    salida.mkdir(parents=True, exist_ok=True)
    tareas = [
        (agencia, cuadrante)
        for cuadrante in CUADRANTES
        for agencia in agencias
    ]
    por_agencia: dict[str, list[dict]] = {agencia: [] for agencia in agencias}
    errores: dict[str, list[str]] = {agencia: [] for agencia in agencias}
    if not tareas:
        return {"eventos": por_agencia, "errores": errores}

    with ThreadPoolExecutor(max_workers=len(tareas)) as ejecutor:
        futuros = {
            ejecutor.submit(
                _CONSULTAS[AGENCIAS[agencia]["formato"]],
                cuadrante,
                inicio,
                fin,
                minmag,
            ): (agencia, cuadrante["nombre"])
            for agencia, cuadrante in tareas
        }
        for hechos, futuro in enumerate(as_completed(futuros), start=1):
            agencia, nombre = futuros[futuro]
            try:
                por_agencia[agencia].extend(futuro.result())
            except Exception as exc:  # noqa: BLE001 - se informa por agencia
                LOG.warning("Agencia %s (%s): %s", agencia, nombre, exc)
                errores[agencia].append(f"{nombre}: {exc}")
            if progreso is not None:
                progreso(
                    hechos / len(tareas),
                    f"Consultando {agencia} · {nombre}",
                )

    for agencia in agencias:
        eventos = [
            evento
            for evento in _deduplicar(por_agencia[agencia])
            if _en_ventana(evento, inicio, fin)
        ]
        eventos.sort(key=lambda evento: evento["_dt"])
        por_agencia[agencia] = eventos
        encabezados, filas = _csv_consulta(eventos)
        _escribir_csv(
            salida / f"consulta_{AGENCIAS[agencia]['sufijo']}.csv",
            encabezados,
            filas,
        )
    return {"eventos": por_agencia, "errores": errores}


# ---------------------------------------------------------------------------
# Asociación
# ---------------------------------------------------------------------------


def _mejor_referencia(referencias: list[dict], agencia_evento: dict) -> dict | None:
    mejor = None
    mejor_dt = None
    mejor_distancia = None
    for referencia in referencias:
        dt = abs((referencia["_dt"] - agencia_evento["_dt"]).total_seconds())
        if dt > VENTANA_SEG:
            continue
        distancia = distancia_km(
            referencia["_lat"],
            referencia["_lon"],
            agencia_evento["latitud"],
            agencia_evento["longitud"],
        )
        if distancia is None or distancia > TOL_KM:
            continue
        if (
            mejor_dt is None
            or dt < mejor_dt
            or (dt == mejor_dt and distancia < (mejor_distancia or distancia + 1))
        ):
            mejor = referencia
            mejor_dt = dt
            mejor_distancia = distancia
    return mejor


def _delta(referencia: dict, agencia_evento: dict) -> dict:
    dt = abs((referencia["_dt"] - agencia_evento["_dt"]).total_seconds())
    distancia = distancia_km(
        referencia["_lat"],
        referencia["_lon"],
        agencia_evento["latitud"],
        agencia_evento["longitud"],
    )
    prof_ref = _numero(referencia.get("profundidad_km"))
    prof_ag = _numero(agencia_evento.get("prof"))
    dprof = (
        abs(prof_ref - prof_ag)
        if prof_ref is not None and prof_ag is not None
        else None
    )
    mag_ref = _numero(referencia.get("magnitud"))
    mag_ag = _numero(agencia_evento.get("magnitud"))
    dmag = (
        abs(mag_ref - mag_ag)
        if mag_ref is not None and mag_ag is not None
        else None
    )
    tipo_ref = _texto(referencia.get("tipo_mag")).casefold()
    tipo_ag = _texto(agencia_evento.get("tipo_mag")).casefold()
    flag_tipo_mag = bool(
        tipo_ref and tipo_ag and tipo_ref != tipo_ag
    )
    flag_dist = (
        distancia is not None and distancia > UMBRAL_DISTANCIA_FLAG
    )
    flag_prof = dprof is not None and dprof > UMBRAL_PROF_FLAG
    flag_mag = dmag is not None and dmag > TOL_MAG
    marcas = []
    if dt > UMBRAL_TIEMPO_FLAG:
        marcas.append("time")
    if flag_dist:
        marcas.append("dist")
    if flag_prof:
        marcas.append("prof")
    if flag_mag:
        marcas.append("mag")
    if flag_tipo_mag:
        marcas.append("type")
    return {
        "agencia": agencia_evento["agencia"],
        "fecha_hora": agencia_evento["fecha_hora"],
        "latitud": agencia_evento["latitud"],
        "longitud": agencia_evento["longitud"],
        "prof": agencia_evento["prof"],
        "magnitud": agencia_evento["magnitud"],
        "tipo_mag": agencia_evento["tipo_mag"],
        "referencia": agencia_evento["referencia"],
        "dt_seg": round(dt, 1),
        "dist_km": None if distancia is None else round(distancia, 1),
        "dprof": None if dprof is None else round(dprof, 1),
        "dmag": None if dmag is None else round(dmag, 1),
        "flag_tiempo": dt > UMBRAL_TIEMPO_FLAG,
        "flag_dist": flag_dist,
        "flag_prof": flag_prof,
        "flag_mag": flag_mag,
        "flag_tipo_mag": flag_tipo_mag,
        "flags": "-".join(marcas) + ("-" if marcas else ""),
    }


def _mismo_evento(referencia: dict, evento: dict) -> bool:
    dt = abs((referencia["_dt"] - evento["_dt"]).total_seconds())
    if dt > VENTANA_SEG:
        return False
    distancia = distancia_km(
        referencia.get("latitud", referencia.get("_lat")),
        referencia.get("longitud", referencia.get("_lon")),
        evento.get("latitud"),
        evento.get("longitud"),
    )
    return distancia is not None and distancia <= TOL_KM


def _asociar_entre_agencias(eventos: list[dict]) -> list[list[dict]]:
    """Agrupa eventos de agencias distintas que representan el mismo sismo."""
    grupos: list[list[dict]] = []
    for evento in eventos:
        colocado = False
        for grupo in grupos:
            if any(miembro["agencia"] == evento["agencia"] for miembro in grupo):
                continue
            if any(_mismo_evento(miembro, evento) for miembro in grupo):
                grupo.append(evento)
                colocado = True
                break
        if not colocado:
            grupos.append([evento])
    return grupos


def _max_distancia(grupo: list[dict]) -> float | None:
    maximo = None
    for indice, primero in enumerate(grupo):
        for segundo in grupo[indice + 1 :]:
            distancia = distancia_km(
                primero["latitud"],
                primero["longitud"],
                segundo["latitud"],
                segundo["longitud"],
            )
            if distancia is not None and (maximo is None or distancia > maximo):
                maximo = distancia
    return None if maximo is None else round(maximo, 1)


def _texto_agencias(soluciones: list[dict], etiqueta_referencia: str) -> str:
    grupos: dict[tuple, list[str]] = {}
    orden: list[tuple] = []
    for solucion in soluciones:
        nombre = _texto(solucion.get("agencia")) or etiqueta_referencia
        latitud = _numero(solucion.get("latitud"))
        longitud = _numero(solucion.get("longitud"))
        clave = (
            ("?", len(orden))
            if latitud is None or longitud is None
            else (round(latitud, 3), round(longitud, 3))
        )
        if clave not in grupos:
            grupos[clave] = []
            orden.append(clave)
        if nombre and nombre not in grupos[clave]:
            grupos[clave].append(nombre)
    return " + ".join("≡".join(grupos[clave]) for clave in orden)


def comparar(
    referencia_eventos: list[dict],
    agencias_eventos: dict[str, list[dict]],
    *,
    referencia: str = "eventquery",
    referencia_etiqueta: str = "",
    inicio: datetime | None = None,
    fin: datetime | None = None,
    minmag: float = 0.0,
    errores: dict[str, list[str]] | None = None,
) -> dict:
    """Asocia los eventos de agencia con el catálogo de referencia."""
    etiqueta_referencia = referencia_etiqueta or referencia
    referencias = [dict(evento) for evento in referencia_eventos]
    for referencia_evento in referencias:
        referencia_evento["agencias"] = []

    sin_contraparte: list[dict] = []
    for agencia, eventos in agencias_eventos.items():
        for evento in eventos:
            mejor = _mejor_referencia(referencias, evento)
            if mejor is None:
                sin_contraparte.append(evento)
                continue
            mejor["agencias"].append(_delta(mejor, evento))

    comparacion = []
    for indice, referencia_evento in enumerate(referencias):
        detalle = sorted(
            referencia_evento["agencias"],
            key=lambda item: (
                list(AGENCIAS).index(item["agencia"])
                if item["agencia"] in AGENCIAS
                else 99,
                item["dist_km"] if item["dist_km"] is not None else 99999,
            ),
        )
        distancias = [
            item["dist_km"]
            for item in detalle
            if item["dist_km"] is not None
        ]
        comparacion.append(
            {
                "fila": indice,
                "evento": referencia_evento.get("evento", ""),
                "id_evento_fuente": referencia_evento.get("id_evento_fuente", ""),
                "fila_catalogo": referencia_evento.get("fila_catalogo"),
                "fecha_hora": referencia_evento["fecha_hora"],
                "latitud": referencia_evento["latitud"],
                "longitud": referencia_evento["longitud"],
                "profundidad_km": referencia_evento.get("profundidad_km"),
                "magnitud": referencia_evento.get("magnitud"),
                "tipo_mag": referencia_evento.get("tipo_mag", ""),
                "percibido": referencia_evento.get("percibido", ""),
                "referencia": referencia_evento.get("referencia", ""),
                "agencias_texto": _texto_agencias(
                    [
                        {
                            "agencia": etiqueta_referencia,
                            "latitud": referencia_evento["latitud"],
                            "longitud": referencia_evento["longitud"],
                        },
                        *detalle,
                    ],
                    etiqueta_referencia,
                ),
                "n_agencias": len(detalle),
                "dist_max_km": max(distancias) if distancias else None,
                "agencias": detalle,
            }
        )
    comparacion.sort(key=lambda fila: fila["fecha_hora"], reverse=True)

    grupos = _asociar_entre_agencias(sin_contraparte)
    sin_contraparte_listado = []
    for indice, grupo in enumerate(grupos):
        grupo.sort(key=lambda evento: evento["_dt"])
        representante = grupo[0]
        sin_contraparte_listado.append(
            {
                "fila": indice,
                "fecha_hora": representante["fecha_hora"],
                "latitud": representante["latitud"],
                "longitud": representante["longitud"],
                "prof": representante["prof"],
                "magnitud": representante["magnitud"],
                "tipo_mag": representante["tipo_mag"],
                "referencia": representante["referencia"],
                "agencias_texto": _texto_agencias(grupo, ""),
                "n_agencias": len(grupo),
                "dist_max_km": _max_distancia(grupo),
                "agencias": [
                    {
                        "agencia": evento["agencia"],
                        "fecha_hora": evento["fecha_hora"],
                        "latitud": evento["latitud"],
                        "longitud": evento["longitud"],
                        "prof": evento["prof"],
                        "magnitud": evento["magnitud"],
                        "tipo_mag": evento["tipo_mag"],
                        "referencia": evento["referencia"],
                    }
                    for evento in grupo
                ],
            }
        )
    sin_contraparte_listado.sort(
        key=lambda fila: fila["fecha_hora"], reverse=True
    )
    for indice, fila in enumerate(sin_contraparte_listado):
        fila["fila"] = indice

    pares = sum(len(fila["agencias"]) for fila in comparacion)
    sin_contraparte_eventos = sum(
        len(fila["agencias"]) for fila in sin_contraparte_listado
    )
    por_agencia = {
        agencia: {
            "eventos": len(agencias_eventos.get(agencia, [])),
            "con_contraparte": sum(
                1
                for fila in comparacion
                for detalle in fila["agencias"]
                if detalle["agencia"] == agencia
            ),
            "sin_contraparte": sum(
                1
                for fila in sin_contraparte_listado
                for detalle in fila["agencias"]
                if detalle["agencia"] == agencia
            ),
        }
        for agencia in AGENCIAS
        if agencia in agencias_eventos
    }
    resumen = {
        "esquema": ESQUEMA_AGENCIAS,
        "version_asociacion": VERSION_ASOCIACION,
        "referencia": referencia,
        "referencia_etiqueta": etiqueta_referencia,
        "eventos_referencia": len(comparacion),
        "con_contraparte": sum(1 for fila in comparacion if fila["agencias"]),
        "sin_contraparte": len(sin_contraparte_listado),
        "sin_contraparte_eventos": sin_contraparte_eventos,
        "pares": pares,
        "por_agencia": por_agencia,
        "errores": errores or {},
    }
    cobertura = _cobertura(
        agencias_eventos,
        inicio,
        fin,
        minmag,
        errores or {},
    )
    return {
        "resumen": resumen,
        "comparacion": comparacion,
        "sin_contraparte": sin_contraparte_listado,
        "cobertura": cobertura,
    }


def _cobertura(
    agencias_eventos: dict[str, list[dict]],
    inicio: datetime | None,
    fin: datetime | None,
    minmag: float,
    errores: dict[str, list[str]],
) -> dict:
    filas = []
    for agencia in AGENCIAS:
        if agencia not in agencias_eventos:
            continue
        instantes = [
            evento["_dt"]
            for evento in agencias_eventos[agencia]
            if evento.get("_dt") is not None
        ]
        desde = min(instantes) if instantes else None
        hasta = max(instantes) if instantes else None
        rezago = ""
        if fin is not None and hasta is not None:
            dias = (fin - hasta).total_seconds() / 86400.0
            if dias > 0.05:
                rezago = f"{dias:.1f} d"
        filas.append(
            {
                "agencia": agencia,
                "eventos": len(instantes),
                "desde": desde.strftime("%Y-%m-%d %H:%M:%S") if desde else "",
                "hasta": hasta.strftime("%Y-%m-%d %H:%M:%S") if hasta else "",
                "rezago": rezago,
                "error": "; ".join(errores.get(agencia) or []),
            }
        )
    return {
        "solicitada": {
            "desde": inicio.strftime("%Y-%m-%d %H:%M:%S") if inicio else "",
            "hasta": fin.strftime("%Y-%m-%d %H:%M:%S") if fin else "",
            "minmag": minmag,
        },
        "agencias": filas,
    }


# ---------------------------------------------------------------------------
# Persistencia
# ---------------------------------------------------------------------------


def _csv_comparacion(workspace: Path, resultado: dict) -> None:
    salida = ruta_salida(workspace)
    encabezados_ref = [
        "Fecha_Hora",
        "Latitud",
        "Longitud",
        "Prof.",
        "Mag.",
        "Tipo Mag.",
        "Agencia",
        "Fecha_Hora agencia",
        "Latitud agencia",
        "Longitud agencia",
        "Prof. agencia",
        "Mag. agencia",
        "Tipo mag. agencia",
        "Δt (s)",
        "Dist (km)",
        "Δprof (km)",
        "Δmag",
        "Fuera de rango",
    ]
    filas_ref = []
    for fila in resultado["comparacion"]:
        base = [
            fila["fecha_hora"],
            fila["latitud"],
            fila["longitud"],
            "" if fila["profundidad_km"] is None else fila["profundidad_km"],
            "" if fila["magnitud"] is None else fila["magnitud"],
            fila["tipo_mag"],
        ]
        if not fila["agencias"]:
            filas_ref.append(base + [""] * 12)
        for detalle in fila["agencias"]:
            filas_ref.append(
                base
                + [
                    detalle["agencia"],
                    detalle["fecha_hora"],
                    detalle["latitud"],
                    detalle["longitud"],
                    "" if detalle["prof"] is None else detalle["prof"],
                    "" if detalle["magnitud"] is None else detalle["magnitud"],
                    detalle["tipo_mag"],
                    detalle["dt_seg"],
                    "" if detalle["dist_km"] is None else detalle["dist_km"],
                    "" if detalle["dprof"] is None else detalle["dprof"],
                    "" if detalle["dmag"] is None else detalle["dmag"],
                    detalle["flags"],
                ]
            )

    encabezados_larga = [
        "Asociado",
        "Fuente",
        "Fecha_Hora",
        "Latitud",
        "Longitud",
        "Prof.",
        "Mag.",
        "Tipo Mag.",
        "Referencia",
        "Δt (s)",
        "Dist (km)",
        "Δprof (km)",
        "Δmag",
        "Fuera de rango",
    ]
    filas_larga = []
    for indice, fila in enumerate(resultado["comparacion"], start=1):
        filas_larga.append(
            [
                indice,
                resultado["resumen"]["referencia_etiqueta"],
                fila["fecha_hora"],
                fila["latitud"],
                fila["longitud"],
                "" if fila["profundidad_km"] is None else fila["profundidad_km"],
                "" if fila["magnitud"] is None else fila["magnitud"],
                fila["tipo_mag"],
                fila["referencia"],
                "",
                "",
                "",
                "",
                "",
            ]
        )
        for detalle in fila["agencias"]:
            filas_larga.append(
                [
                    indice,
                    detalle["agencia"],
                    detalle["fecha_hora"],
                    detalle["latitud"],
                    detalle["longitud"],
                    "" if detalle["prof"] is None else detalle["prof"],
                    "" if detalle["magnitud"] is None else detalle["magnitud"],
                    detalle["tipo_mag"],
                    detalle["referencia"],
                    detalle["dt_seg"],
                    "" if detalle["dist_km"] is None else detalle["dist_km"],
                    "" if detalle["dprof"] is None else detalle["dprof"],
                    "" if detalle["dmag"] is None else detalle["dmag"],
                    detalle["flags"],
                ]
            )

    encabezados_sp = [
        "Agencia",
        "Fecha_Hora",
        "Latitud",
        "Longitud",
        "Prof.",
        "Mag.",
        "Tipo Mag.",
        "Referencia",
    ]
    filas_sp = [
        [
            detalle["agencia"],
            detalle["fecha_hora"],
            detalle["latitud"],
            detalle["longitud"],
            "" if detalle["prof"] is None else detalle["prof"],
            "" if detalle["magnitud"] is None else detalle["magnitud"],
            detalle["tipo_mag"],
            detalle["referencia"],
        ]
        for fila in resultado["sin_contraparte"]
        for detalle in fila["agencias"]
    ]

    encabezados_sp_listado = [
        "Fecha_Hora",
        "Latitud",
        "Longitud",
        "Prof.",
        "Mag.",
        "Agencias",
        "Δmáx (km)",
    ]
    filas_sp_listado = [
        [
            fila["fecha_hora"],
            fila["latitud"],
            fila["longitud"],
            "" if fila["prof"] is None else fila["prof"],
            "" if fila["magnitud"] is None else fila["magnitud"],
            fila["agencias_texto"],
            "" if fila["dist_max_km"] is None else fila["dist_max_km"],
        ]
        for fila in resultado["sin_contraparte"]
    ]

    _escribir_csv(salida / "comparacion_agencias.csv", encabezados_ref, filas_ref)
    _escribir_csv(
        salida / "comparacion_agencias_larga.csv",
        encabezados_larga,
        filas_larga,
    )
    _escribir_csv(
        salida / "agencias_sin_contraparte.csv",
        encabezados_sp,
        filas_sp,
    )
    _escribir_csv(
        salida / "agencias_sin_contraparte_listado.csv",
        encabezados_sp_listado,
        filas_sp_listado,
    )

    cobertura = resultado["cobertura"]
    encabezados_cobertura = [
        "Agencia",
        "Eventos",
        "Desde (UTC)",
        "Hasta (UTC)",
        "Rezago",
        "Error",
    ]
    filas_cobertura = [
        [
            fila["agencia"],
            fila["eventos"],
            fila["desde"],
            fila["hasta"],
            fila["rezago"],
            fila["error"],
        ]
        for fila in cobertura["agencias"]
    ]
    solicitada = cobertura["solicitada"]
    filas_cobertura.append(
        [
            "Solicitada",
            "",
            solicitada["desde"],
            solicitada["hasta"],
            "",
            "",
        ]
    )
    _escribir_csv(
        salida / "cobertura_agencias.csv",
        encabezados_cobertura,
        filas_cobertura,
    )


def _publico(resultado: dict) -> dict:
    """Copia serializable del resultado, sin claves internas."""
    limpio = {
        "resumen": resultado["resumen"],
        "comparacion": resultado["comparacion"],
        "sin_contraparte": resultado["sin_contraparte"],
        "cobertura": resultado["cobertura"],
    }
    return limpio


def guardar_estado(workspace: Path, datos: dict) -> None:
    salida = ruta_salida(workspace)
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "estado.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def leer_estado(workspace: Path) -> dict:
    ruta = ruta_salida(workspace) / "estado.json"
    if not ruta.is_file():
        return {}
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def leer_resumen(workspace: Path) -> dict | None:
    ruta = ruta_salida(workspace) / "resumen.json"
    if not ruta.is_file():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def leer_resultado(workspace: Path) -> dict | None:
    ruta = ruta_salida(workspace) / "comparacion_agencias.json"
    if not ruta.is_file():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def generar(
    workspace: Path,
    referencia: str,
    agencias: list[str] | tuple[str, ...],
    inicio: datetime,
    fin: datetime,
    minmag: float,
    *,
    referencia_etiqueta: str = "",
    progreso=None,
    task_id: str = "",
) -> dict:
    """Descarga, asocia y persiste la comparación completa."""
    workspace = Path(workspace)
    salida = ruta_salida(workspace)
    salida.mkdir(parents=True, exist_ok=True)
    etiqueta = referencia_etiqueta or referencia
    guardar_estado(
        workspace,
        {
            "estado": "running",
            "task_id": task_id,
            "referencia": referencia,
            "agencias": list(agencias),
            "periodo": {
                "desde": inicio.strftime("%Y-%m-%d %H:%M:%S"),
                "hasta": fin.strftime("%Y-%m-%d %H:%M:%S"),
            },
            "minmag": minmag,
            "iniciado": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        },
    )
    try:
        if progreso is not None:
            progreso(0.02, "Leyendo el catálogo de referencia")
        referencias = eventos_referencia(workspace, referencia, minmag)
        if progreso is not None:
            progreso(0.08, f"{len(referencias)} eventos de referencia")
        descarga = descargar(
            workspace,
            agencias,
            inicio,
            fin,
            minmag,
            progreso=(
                None
                if progreso is None
                else lambda fraccion, detalle: progreso(
                    0.08 + 0.72 * fraccion, detalle
                )
            ),
        )
        if progreso is not None:
            progreso(0.85, "Asociando soluciones")
        resultado = comparar(
            referencias,
            descarga["eventos"],
            referencia=referencia,
            referencia_etiqueta=etiqueta,
            inicio=inicio,
            fin=fin,
            minmag=minmag,
            errores=descarga["errores"],
        )
        resultado["resumen"]["generado"] = datetime.now(UTC).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        resultado["resumen"]["periodo"] = {
            "desde": inicio.strftime("%Y-%m-%d %H:%M:%S"),
            "hasta": fin.strftime("%Y-%m-%d %H:%M:%S"),
            "minmag": minmag,
        }
        resultado["resumen"]["agencias"] = list(agencias)
        _csv_comparacion(workspace, resultado)
        (salida / "comparacion_agencias.json").write_text(
            json.dumps(_publico(resultado), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (salida / "resumen.json").write_text(
            json.dumps(resultado["resumen"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        guardar_estado(
            workspace,
            {
                "estado": "ok",
                "generado": resultado["resumen"]["generado"],
                "referencia": referencia,
                "agencias": list(agencias),
                "periodo": resultado["resumen"]["periodo"],
                "resumen": resultado["resumen"],
            },
        )
        if progreso is not None:
            progreso(1.0, "Comparación terminada")
        return resultado
    except Exception as exc:  # noqa: BLE001 - el estado queda en el workspace
        guardar_estado(
            workspace,
            {
                "estado": "error",
                "mensaje": str(exc),
                "generado": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            },
        )
        raise


# ---------------------------------------------------------------------------
# Adaptación para mapas
# ---------------------------------------------------------------------------


def eventos_mapa(resultado: dict, vista: str, fila: int | None = None) -> list[dict]:
    """Eventos en el contrato interno de ``plotear`` para una vista o fila."""
    if vista == "comparacion":
        filas = resultado.get("comparacion") or []
        if fila is not None:
            filas = [
                item for item in filas if int(item.get("fila", -1)) == int(fila)
            ]
        eventos = []
        for item in filas:
            agencias = [
                {
                    "agencia": detalle["agencia"],
                    "fecha hora": detalle["fecha_hora"],
                    "latitud": detalle["latitud"],
                    "longitud": detalle["longitud"],
                    "prof": detalle["prof"],
                    "magnitud": detalle["magnitud"],
                    "tipo": detalle["tipo_mag"],
                    "referencia": detalle["referencia"],
                }
                for detalle in item.get("agencias") or []
            ]
            eventos.append(
                {
                    "rol": "referencia" if agencias else None,
                    "fecha hora": item["fecha_hora"],
                    "latitud": item["latitud"],
                    "longitud": item["longitud"],
                    "prof": item["profundidad_km"],
                    "magnitud": item["magnitud"],
                    "tipo": item["tipo_mag"],
                    "percibido": item.get("percibido") or "",
                    "agencia": "",
                    "agencias": agencias,
                }
            )
        return eventos

    filas = resultado.get("sin_contraparte") or []
    if fila is not None:
        filas = [item for item in filas if int(item.get("fila", -1)) == int(fila)]
    eventos = []
    for item in filas:
        for detalle in item.get("agencias") or []:
            eventos.append(
                {
                    "rol": "agencia",
                    "fecha hora": detalle["fecha_hora"],
                    "latitud": detalle["latitud"],
                    "longitud": detalle["longitud"],
                    "prof": detalle["prof"],
                    "magnitud": detalle["magnitud"],
                    "tipo": detalle["tipo_mag"],
                    "percibido": "",
                    "agencia": detalle["agencia"],
                    "referencia": detalle["referencia"],
                }
            )
    return eventos


def etiqueta_agencia(agencia: str) -> str:
    return AGENCIAS.get(agencia, {}).get("etiqueta", agencia)


def resumen_para_pagina(resultado: dict | None) -> dict | None:
    if not resultado:
        return None
    return resultado.get("resumen")


def csv_disponible(workspace: Path, nombre: str) -> Path | None:
    ruta = ruta_salida(workspace) / nombre
    return ruta if ruta.is_file() else None
