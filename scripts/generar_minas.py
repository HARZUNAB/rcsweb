#!/usr/bin/env python3
"""Genera ``app/data/minas.csv`` desde fuentes públicas.

Fuentes:
- SERNAGEOMIN / Ministerio de Minería, catastro de faenas mineras.
  https://datos.gob.cl/dataset/413064b2-aa5c-4ace-b429-323c40161fa5
- USGS Mineral Resources Data System (MRDS), versión 2022.
  https://mrdata.usgs.gov/mrds/

El archivo resultante es una referencia geográfica, no un catálogo oficial
actualizado. Cada fila conserva ``fuente`` e ``id_origen`` para auditoría.
"""

from __future__ import annotations

import argparse
import csv
import unicodedata
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FAENAS_URL = (
    "https://datos.gob.cl/dataset/413064b2-aa5c-4ace-b429-323c40161fa5/"
    "resource/4553d1f8-92fe-4007-9ce3-520db1540a64/download/faenas-en-chile.csv"
)
MRDS_URL = "https://mrdata.usgs.gov/mrds/mrds-csv.zip"

COLUMNAS = (
    "nombre",
    "lat",
    "lon",
    "pais",
    "region",
    "comuna",
    "tipo",
    "estado",
    "empresa",
    "recurso",
    "fuente",
    "id_origen",
    "nombre_fuente",
    "dist_frontera_km",
)

TIPOS_FAENA = {
    "MINA SUBTERRANEA": "Subterránea",
    "MINA RAJO ABIERTO": "Rajo abierto",
    "CANTERA": "Cantera",
    "MINA - LAVADERO": "Lavadero",
    "BOCA MINA": "Boca mina",
}

TIPOS_MRDS = {
    "Underground": "Subterránea",
    "Surface": "Rajo abierto",
    "Surface/Underground": "Mixta",
    "Surface, Underground": "Mixta",
    "Unknown": "Mina",
    "": "Mina",
}

ESTADOS_MRDS = {
    "Producer": "Productor",
    "Past Producer": "Productor pasado",
}

REGIONES = {
    "15": "Arica y Parinacota",
    "01": "Tarapacá",
    "02": "Antofagasta",
    "03": "Atacama",
    "04": "Coquimbo",
    "05": "Valparaíso",
    "06": "O'Higgins",
    "07": "Maule",
    "08": "Biobío",
    "09": "Araucanía",
    "10": "Los Lagos",
    "11": "Aysén",
    "12": "Magallanes",
    "13": "Metropolitana",
    "14": "Los Ríos",
    "16": "Ñuble",
}

PAISES_VECINOS = {"Argentina", "Bolivia", "Peru"}
PRODUCTORES = {"Producer", "Past Producer"}
EXCLUIR_NOMBRE = ("unnamed", "occurrence", "occurence", "quarry", "cantera")
SUR_CHILE_LAT = -36.0
BUFFER_FRONTERA_KM = 40.0


def _texto(valor) -> str:
    return " ".join(str(valor or "").split())


def _numero(valor) -> float | None:
    try:
        return float(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _sin_acentos(texto: str) -> str:
    return (
        unicodedata.normalize("NFKD", texto)
        .encode("ascii", "ignore")
        .decode("ascii")
    )


def _nombre_legible(nombre: str) -> str:
    texto = _texto(nombre)
    if not texto:
        return ""
    mayusculas = texto.upper()
    if mayusculas.startswith("MINA - "):
        texto = texto[7:]
    elif mayusculas.startswith("MINA "):
        texto = texto[5:]
    return texto.title()


def _descargar(url: str, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.is_file() and destino.stat().st_size > 0:
        return destino
    print(f"Descargando {url}")
    with urllib.request.urlopen(url) as respuesta:  # noqa: S310
        destino.write_bytes(respuesta.read())
    return destino


def _leer_faenas(ruta: Path) -> list[dict]:
    filas = []
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            tipo = _texto(fila.get("TIPO INST"))
            if tipo not in TIPOS_FAENA:
                continue
            lat = _numero(fila.get("Norte"))
            lon = _numero(fila.get("Este"))
            if lat is None or lon is None:
                continue
            if not (-56.0 <= lat <= -17.0 and -82.0 <= lon <= -60.0):
                continue
            nombre_fuente = _texto(fila.get("NOMBRE F"))
            nombre = _nombre_legible(nombre_fuente)
            if not nombre:
                continue
            region = REGIONES.get(_texto(fila.get("REGION FA")), "")
            filas.append(
                {
                    "nombre": nombre,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "pais": "Chile",
                    "region": region,
                    "comuna": _texto(fila.get("COMUNA F")),
                    "tipo": TIPOS_FAENA[tipo],
                    "estado": _texto(fila.get("ESTADO")).title(),
                    "empresa": _texto(fila.get("NOMBRE EM")),
                    "recurso": _texto(fila.get("RECURSO M")),
                    "fuente": "SERNAGEOMIN 2020",
                    "id_origen": _texto(fila.get("ID")),
                    "nombre_fuente": nombre_fuente,
                    "dist_frontera_km": "",
                }
            )
    return filas


def _poligono_chile():
    import shapefile
    from cartopy.io import shapereader
    from shapely.geometry import shape

    ruta = shapereader.natural_earth(
        resolution="50m", category="cultural", name="admin_0_countries"
    )
    lector = shapefile.Reader(ruta)
    campos = [campo[0] for campo in lector.fields[1:]]
    for registro in lector.iterShapeRecords():
        datos = dict(zip(campos, registro.record))
        if datos.get("ADM0_A3") == "CHL":
            return shape(registro.shape.__geo_interface__)
    raise ValueError("Natural Earth no trajo el polígono de Chile")


def _distancia_frontera(lat: float, lon: float, poligono) -> float:
    from pyproj import Geod
    from shapely.geometry import Point
    from shapely.ops import nearest_points

    cercano = nearest_points(Point(lon, lat), poligono)[1]
    _, _, metros = Geod(ellps="WGS84").inv(lon, lat, cercano.x, cercano.y)
    return metros / 1000.0


def _leer_mrds(
    ruta: Path, buffer_km: float = BUFFER_FRONTERA_KM
) -> list[dict]:
    poligono = None
    filas = []
    with ruta.open(encoding="utf-8", errors="replace", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            pais = _texto(fila.get("country"))
            if pais not in ({"Chile"} | PAISES_VECINOS):
                continue
            if _texto(fila.get("dev_stat")) not in PRODUCTORES:
                continue
            nombre_fuente = _texto(fila.get("site_name"))
            if not nombre_fuente:
                continue
            nombre_bajo = _sin_acentos(nombre_fuente).lower()
            if any(clave in nombre_bajo for clave in EXCLUIR_NOMBRE):
                continue
            lat = _numero(fila.get("latitude"))
            lon = _numero(fila.get("longitude"))
            if lat is None or lon is None:
                continue
            if not (-56.0 <= lat <= -17.0 and -82.0 <= lon <= -60.0):
                continue
            distancia = ""
            if pais == "Chile":
                if lat > SUR_CHILE_LAT:
                    continue
            else:
                if poligono is None:
                    poligono = _poligono_chile()
                km = _distancia_frontera(lat, lon, poligono)
                if km > buffer_km:
                    continue
                distancia = f"{km:.1f}"
            recurso = ", ".join(
                valor
                for valor in (
                    _texto(fila.get("commod1")),
                    _texto(fila.get("commod2")),
                    _texto(fila.get("commod3")),
                )
                if valor
            )
            filas.append(
                {
                    "nombre": nombre_fuente,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "pais": pais,
                    "region": _texto(fila.get("state")),
                    "comuna": _texto(fila.get("county")),
                    "tipo": TIPOS_MRDS.get(
                        _texto(fila.get("work_type")), "Mina"
                    ),
                    "estado": ESTADOS_MRDS[_texto(fila.get("dev_stat"))],
                    "empresa": "",
                    "recurso": recurso,
                    "fuente": "USGS MRDS 2022",
                    "id_origen": _texto(fila.get("dep_id")),
                    "nombre_fuente": nombre_fuente,
                    "dist_frontera_km": distancia,
                }
            )
    return filas


def _clave(fila: dict) -> tuple[str, int, int]:
    return (
        _sin_acentos(fila["nombre"]).upper(),
        round(float(fila["lat"]) * 10000),
        round(float(fila["lon"]) * 10000),
    )


def _deduplicar(filas: list[dict]) -> list[dict]:
    prioridad = {"SERNAGEOMIN 2020": 0, "USGS MRDS 2022": 1}
    elegidas: dict[tuple[str, int, int], dict] = {}
    for fila in filas:
        clave = _clave(fila)
        actual = elegidas.get(clave)
        if actual is None or prioridad[fila["fuente"]] < prioridad[
            actual["fuente"]
        ]:
            elegidas[clave] = fila
    return list(elegidas.values())


def _orden(fila: dict) -> tuple:
    return (
        fila["pais"],
        fila["region"],
        _sin_acentos(fila["nombre"]).upper(),
    )


def _resumen(filas: list[dict]) -> str:
    lineas = ["Minas generadas:"]
    for (fuente, pais), total in sorted(
        Counter((fila["fuente"], fila["pais"]) for fila in filas).items()
    ):
        lineas.append(f"  {fuente} · {pais}: {total}")
    lineas.append(f"  Total: {len(filas)}")
    return "\n".join(lineas)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--faenas", type=Path, help="CSV de faenas de SERNAGEOMIN")
    parser.add_argument("--mrds", type=Path, help="CSV de USGS MRDS")
    parser.add_argument(
        "--salida",
        type=Path,
        default=RAIZ / "app" / "data" / "minas.csv",
        help="Archivo de salida",
    )
    parser.add_argument(
        "--buffer-km",
        type=float,
        default=BUFFER_FRONTERA_KM,
        help="Distancia máxima a la frontera para minas vecinas",
    )
    args = parser.parse_args()

    if args.faenas:
        ruta_faenas = args.faenas
    else:
        ruta_faenas = _descargar(
            FAENAS_URL, RAIZ / "core_data" / "fuentes" / "faenas_chile.csv"
        )
    if args.mrds:
        ruta_mrds = args.mrds
    else:
        archivo = _descargar(
            MRDS_URL, RAIZ / "core_data" / "fuentes" / "mrds-csv.zip"
        )
        with zipfile.ZipFile(archivo) as paquete:
            with paquete.open("mrds.csv") as contenido:
                ruta_mrds = RAIZ / "core_data" / "fuentes" / "mrds.csv"
                if not ruta_mrds.is_file():
                    ruta_mrds.write_bytes(contenido.read())

    filas = _deduplicar(
        _leer_faenas(ruta_faenas)
        + _leer_mrds(ruta_mrds, buffer_km=args.buffer_km)
    )
    filas.sort(key=_orden)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    with args.salida.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas)
    print(_resumen(filas))
    print(f"Escrito: {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
