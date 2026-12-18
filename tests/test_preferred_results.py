"""Pruebas del filtro de soluciones preferidas en resultados."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from app.services import indicios, preferred_results, results

CABECERA_ATRIBUCION = [
    "n_fila_eventquery",
    "fecha_eventquery",
    "lat_eventquery",
    "lon_eventquery",
    "prof_eventquery",
    "mag_eventquery",
    "tipo_mag_eventquery",
    "percibido",
    "fecha_local",
    "lat_local",
    "lon_local",
    "prof_local",
    "mag_local",
    "tipo_mag_local",
    "analista",
    "dt_seg",
    "dlat",
    "dlon",
    "dist_km",
    "n_candidatos",
    "fuente",
]


def _escribir_atribucion_dos_candidatos(workspace: Path) -> None:
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    base = {
        "n_fila_eventquery": "24",
        "fecha_eventquery": "2026-12-01 16:30:30",
        "lat_eventquery": "-18.370",
        "lon_eventquery": "-69.710",
        "prof_eventquery": "95.0",
        "mag_eventquery": "2.9",
        "tipo_mag_eventquery": "MLv",
        "percibido": "N",
        "fecha_local": "2026-12-01 16:30:30",
        "prof_local": "95.0",
        "mag_local": "2.9",
        "tipo_mag_local": "MLv",
        "analista": "yole",
        "dt_seg": "0.0",
        "dlat": "0.004",
        "dlon": "0.004",
        "n_candidatos": "2",
        "fuente": "seiscomp",
    }
    with (datos / "atribucion_seiscomp.csv").open(
        "w", encoding="utf-8", newline=""
    ) as archivo:
        escritor = csv.DictWriter(
            archivo, fieldnames=CABECERA_ATRIBUCION
        )
        escritor.writeheader()
        escritor.writerow(
            {
                **base,
                "lat_local": "-18.430",
                "lon_local": "-69.672",
                "dist_km": "7.784",
            }
        )
        escritor.writerow(
            {
                **base,
                "lat_local": "-18.373",
                "lon_local": "-69.710",
                "dist_km": "0.334",
            }
        )


def _escribir_csv(ruta: Path, campos: list[str], filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=campos)
        escritor.writeheader()
        escritor.writerows(filas)


def test_filtra_no_actualizados_y_repetidos_no_preferentes(tmp_path):
    workspace = tmp_path / "ws"
    _escribir_atribucion_dos_candidatos(workspace)

    indice = indicios.indice_preferencias_cruce(workspace)
    assert len(indice) == 2

    no_actualizados = [
        {
            "fecha_local": "2026-12-01 16:30:30",
            "lat_local": "-18.430",
            "lon_local": "-69.672",
            "analista": "yole",
        },
        {
            "fecha_local": "2026-12-01 16:30:30",
            "lat_local": "-18.373",
            "lon_local": "-69.710",
            "analista": "yole",
        },
    ]
    filtrados = preferred_results.filtrar_no_actualizados(
        workspace, "seiscomp", no_actualizados, indice=indice
    )
    assert len(filtrados) == 1
    assert filtrados[0]["lat_local"] == "-18.373"

    repetidos = [
        {
            "fecha_hora": "2026-12-01 16:30:30",
            "latitud": "-18.430",
            "longitud": "-69.672",
        },
        {
            "fecha_hora": "2026-12-01 16:30:30",
            "latitud": "-18.373",
            "longitud": "-69.710",
        },
    ]
    assert preferred_results.filtrar_repetidos(
        workspace,
        "seiscomp",
        repetidos,
        sufijo="estricto",
        indice=indice,
    ) == []


def test_repetidos_sin_atribucion_se_conservan(tmp_path):
    workspace = tmp_path / "ws"
    _escribir_atribucion_dos_candidatos(workspace)
    filas = [
        {
            "fecha_hora": "2026-12-08 01:38:16",
            "latitud": "-17.263",
            "longitud": "-72.277",
        },
        {
            "fecha_hora": "2026-12-08 01:38:17",
            "latitud": "-17.106",
            "longitud": "-72.128",
        },
    ]
    filtradas = preferred_results.filtrar_repetidos(
        workspace, "seiscomp", filas, sufijo="estricto"
    )
    assert filtradas == filas


def test_cargar_indice_filtra_resultados_guardados_antiguos(tmp_path):
    workspace = tmp_path / "ws"
    _escribir_atribucion_dos_candidatos(workspace)
    resultados = workspace / "resultados"
    _escribir_csv(
        resultados / "no_actualizados_seiscomp.csv",
        ["fecha_local", "lat_local", "lon_local", "analista"],
        [
            {
                "fecha_local": "2026-12-01 16:30:30",
                "lat_local": "-18.430",
                "lon_local": "-69.672",
                "analista": "yole",
            },
            {
                "fecha_local": "2026-12-01 16:30:30",
                "lat_local": "-18.373",
                "lon_local": "-69.710",
                "analista": "yole",
            },
        ],
    )
    _escribir_csv(
        resultados / "repetidos_seiscomp_estricto.csv",
        ["fecha_hora", "latitud", "longitud"],
        [
            {
                "fecha_hora": "2026-12-01 16:30:30",
                "latitud": "-18.430",
                "longitud": "-69.672",
            },
            {
                "fecha_hora": "2026-12-01 16:30:30",
                "latitud": "-18.373",
                "longitud": "-69.710",
            },
        ],
    )
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {},
                "no_actualizados": {
                    "seiscomp": {
                        "archivo": "no_actualizados_seiscomp.csv",
                        "filas": 2,
                    }
                },
                "repetidos": {
                    "seiscomp_estricto": {
                        "archivo": "repetidos_seiscomp_estricto.csv",
                        "filas": 2,
                    }
                },
                "catalogos": {},
            }
        ),
        encoding="utf-8",
    )

    indice = results.cargar_indice(workspace)

    assert indice["resultados_preferidas"] == preferred_results.VERSION
    assert indice["no_actualizados"]["seiscomp"]["filas"] == 1
    assert indice["repetidos"]["seiscomp_estricto"]["filas"] == 0
    _columnas, no_actualizados = results.leer_csv(
        resultados / "no_actualizados_seiscomp.csv"
    )
    assert len(no_actualizados) == 1
    assert no_actualizados[0]["lat_local"] == "-18.373"
    _columnas, repetidos = results.leer_csv(
        resultados / "repetidos_seiscomp_estricto.csv"
    )
    assert repetidos == []
    assert (resultados / "indice.json").is_file()
