"""Referencia geográfica de minas cercanas al epicentro.

El catálogo vive en ``core_data/minas.csv`` (o en la ruta configurada con
``RCS_MINAS_CSV``). Es una referencia para el revisor: no altera la prioridad,
la solución ni el cruce del evento.
"""

from __future__ import annotations

import csv
import logging
import math
from functools import lru_cache
from pathlib import Path

from flask import current_app

LOG = logging.getLogger(__name__)

DATOS = Path(__file__).resolve().parents[1] / "data"
RADIO_KM = 30.0
PROFUNDIDAD_MAX_KM = 40.0
PASO_CELDA = 0.5
PUNTOS_CARDINALES = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")

_CACHE: list[dict] | None = None
_CACHE_FIRMA: tuple[int, int] | None = None
_INDICE: dict[tuple[int, int], list[dict]] | None = None


def ruta_csv() -> Path:
    """Ruta del catálogo de minas, configurable por entorno."""
    try:
        configurada = current_app.config.get("RCS_MINAS_CSV")
    except RuntimeError:
        configurada = None
    if configurada:
        return Path(configurada)
    return DATOS / "minas.csv"


def _estado_archivo() -> tuple[int, int] | None:
    try:
        estado = ruta_csv().stat()
    except OSError:
        return None
    return estado.st_size, estado.st_mtime_ns


def firma() -> str:
    """Firma del archivo para invalidar cachés de pantalla."""
    estado = _estado_archivo()
    if estado is None:
        return "minas:falta"
    return f"minas:{estado[0]}:{estado[1]}"


def _numero(valor) -> float | None:
    try:
        numero = float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numero):
        return None
    return numero


def _texto(valor) -> str:
    return " ".join(str(valor or "").split())


def _cargar_filas() -> list[dict]:
    ruta = ruta_csv()
    if not ruta.is_file():
        return []
    minas: list[dict] = []
    try:
        with ruta.open(encoding="utf-8", newline="") as archivo:
            for fila in csv.DictReader(archivo):
                lat = _numero(fila.get("lat"))
                lon = _numero(fila.get("lon"))
                nombre = _texto(fila.get("nombre"))
                if lat is None or lon is None or not nombre:
                    continue
                if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                    continue
                minas.append(
                    {
                        "nombre": nombre,
                        "lat": lat,
                        "lon": lon,
                        "pais": _texto(fila.get("pais")),
                        "region": _texto(fila.get("region")),
                        "comuna": _texto(fila.get("comuna")),
                        "tipo": _texto(fila.get("tipo")),
                        "estado": _texto(fila.get("estado")),
                        "empresa": _texto(fila.get("empresa")),
                        "recurso": _texto(fila.get("recurso")),
                        "fuente": _texto(fila.get("fuente")),
                    }
                )
    except (OSError, csv.Error):
        LOG.warning("No se pudo leer el catálogo de minas %s", ruta, exc_info=True)
        return []
    return minas


def _indice_celdas(minas: list[dict]) -> dict[tuple[int, int], list[dict]]:
    indice: dict[tuple[int, int], list[dict]] = {}
    for mina in minas:
        celda = (
            math.floor(mina["lat"] / PASO_CELDA),
            math.floor(mina["lon"] / PASO_CELDA),
        )
        indice.setdefault(celda, []).append(mina)
    return indice


def cargar() -> list[dict]:
    """Catálogo de minas, recargado si cambia el archivo."""
    global _CACHE, _CACHE_FIRMA, _INDICE
    estado = _estado_archivo()
    if _CACHE is not None and estado == _CACHE_FIRMA:
        return _CACHE
    _CACHE = _cargar_filas()
    _CACHE_FIRMA = estado
    _INDICE = _indice_celdas(_CACHE)
    return _CACHE


def limpiar_cache() -> None:
    """Olvida el catálogo y las consultas (pruebas)."""
    global _CACHE, _CACHE_FIRMA, _INDICE
    _CACHE = None
    _CACHE_FIRMA = None
    _INDICE = None
    _consulta.cache_clear()


def _direccion(dx: float, dy: float) -> str:
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return ""
    angulo = math.degrees(math.atan2(dx, dy)) % 360.0
    return PUNTOS_CARDINALES[int((angulo + 22.5) // 45.0) % 8]


def _texto_distancia(km: float) -> str:
    if km < 10:
        return f"{km:.1f} km"
    return f"{km:.0f} km"


def _resultado(mina: dict, km: float, dx: float, dy: float) -> dict:
    distancia = _texto_distancia(km)
    direccion = _direccion(dx, dy)
    texto = (
        f"{mina['nombre']} · {distancia} {direccion}".strip()
        if direccion
        else f"{mina['nombre']} · {distancia}"
    )
    lugar = ", ".join(
        valor for valor in (mina["pais"], mina["region"], mina["comuna"]) if valor
    )
    detalles = [
        mina["nombre"],
        mina["tipo"],
        mina["estado"],
        lugar,
        mina["recurso"],
        mina["empresa"],
        f"{distancia} al {direccion}" if direccion else distancia,
        mina["fuente"],
    ]
    return {
        **mina,
        "distancia_km": round(km, 1),
        "distancia_texto": distancia,
        "direccion": direccion,
        "texto": texto,
        "tooltip": " · ".join(valor for valor in detalles if valor),
    }


def _buscar(lat: float, lon: float) -> dict | None:
    minas = cargar()
    if not minas:
        return None
    indice = _INDICE or {}
    radio_lat = RADIO_KM / 111.0
    coseno = max(math.cos(math.radians(lat)), 0.01)
    radio_lon = RADIO_KM / (111.0 * coseno)
    filas = range(
        math.floor((lat - radio_lat) / PASO_CELDA),
        math.floor((lat + radio_lat) / PASO_CELDA) + 1,
    )
    columnas = range(
        math.floor((lon - radio_lon) / PASO_CELDA),
        math.floor((lon + radio_lon) / PASO_CELDA) + 1,
    )
    mejor: dict | None = None
    mejor_km: float | None = None
    mejor_dx = 0.0
    mejor_dy = 0.0
    for fila in filas:
        for columna in columnas:
            for mina in indice.get((fila, columna), ()):
                lat_media = math.radians((lat + mina["lat"]) / 2.0)
                dx = (mina["lon"] - lon) * 111.0 * math.cos(lat_media)
                dy = (mina["lat"] - lat) * 111.0
                km = math.hypot(dx, dy)
                if km > RADIO_KM:
                    continue
                if mejor_km is None or km < mejor_km:
                    mejor = mina
                    mejor_km = km
                    mejor_dx = dx
                    mejor_dy = dy
    if mejor is None or mejor_km is None:
        return None
    return _resultado(mejor, mejor_km, mejor_dx, mejor_dy)


@lru_cache(maxsize=16384)
def _consulta(firma_archivo: str, lat: float, lon: float) -> dict | None:
    del firma_archivo  # solo forma parte de la clave de caché
    return _buscar(lat, lon)


def mina_cercana(lat, lon, profundidad_km=None) -> dict | None:
    """Mina más cercana dentro del radio, para un evento somero.

    Devuelve ``None`` si faltan coordenadas o profundidad, si el evento supera
    la profundidad máxima o si no hay minas dentro del radio.
    """
    latitud = _numero(lat)
    longitud = _numero(lon)
    profundidad = _numero(profundidad_km)
    if latitud is None or longitud is None or profundidad is None:
        return None
    if profundidad > PROFUNDIDAD_MAX_KM:
        return None
    if not (-90.0 <= latitud <= 90.0 and -180.0 <= longitud <= 180.0):
        return None
    resultado = _consulta(
        firma(), round(latitud, 5), round(longitud, 5)
    )
    return dict(resultado) if resultado else None
