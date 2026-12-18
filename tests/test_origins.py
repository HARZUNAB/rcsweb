"""Pruebas de la comparación de orígenes alternativos de SeisComp."""

from __future__ import annotations

import csv
from pathlib import Path

from app.domain.catalogs import canonical
from app.services import origins


def _origen(
    event_id: str = "seiscomp:000001",
    origin_id: str = "Origin/1",
    *,
    preferred: bool = False,
    fases: int = 10,
    estaciones: int = 8,
    rms: float = 0.3,
    magnitud: float = 4.5,
    modo: str = "manual",
) -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": event_id,
        "origin_id": origin_id,
        "is_preferred": preferred,
        "event_time": "2026-10-01 00:00:00",
        "latitude": -30.0,
        "longitude": -71.0,
        "depth_km": 30.0,
        "used_phase_count": fases,
        "used_station_count": estaciones,
        "associated_phase_count": fases + 2,
        "rms": rms,
        "azimuthal_gap": 120.0,
        "evaluation_status": "confirmed",
        "evaluation_mode": modo,
        "agency": "CSN",
        "operator": "analista",
        "region": "Chile",
        "magnitude": magnitud,
        "magnitude_type": "MLv",
        "magnitude_station_count": 7,
        "magnitude_status": "confirmed",
        "magnitude_author": "analista",
        "magnitudes": "MLv 4.50 (7 est.)",
    }


def test_detecta_alternativa_con_mas_fases():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(origin_id="Origin/2", fases=12),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["tiene_alternativa_mejor"] is True
    assert item["delta_fases"] == 2
    assert item["prioridad"] == "Informativa"
    assert item["mejor_es_manual"] is True
    assert "manual" in item["texto_alerta"]


def test_alternativa_automatica_no_es_manual():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(origin_id="Origin/2", fases=12, modo="automatic"),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["mejor_es_manual"] is False
    assert item["hay_alternativa_manual"] is False
    assert "automática" in item["texto_alerta"]


def test_manual_adicional_se_informa_si_la_mejor_es_automatica():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(
                origin_id="Origin/automatica",
                fases=14,
                modo="automatic",
            ),
            _origen(origin_id="Origin/manual", fases=12, modo="manual"),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["mejor_es_manual"] is False
    assert item["hay_alternativa_manual"] is True
    assert "también hay una solución manual" in item["texto_alerta"]


def test_manual_con_menos_fases_no_cuenta():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=12),
            _origen(origin_id="Origin/2", fases=10, modo="manual"),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["tiene_alternativa_mejor"] is False
    assert item["mejor_es_manual"] is False
    assert item["hay_alternativa_manual"] is False
    assert item["texto_alerta"] == ""


def test_fase_extra_automatica_clasifica_como_mixta():
    fases = {
        ("seiscomp:000001", "Origin/1"): {
            "total": 16,
            "manual": 16,
            "automatic": 0,
            "sin_dato": 0,
        },
        ("seiscomp:000001", "Origin/2"): {
            "total": 17,
            "manual": 16,
            "automatic": 1,
            "sin_dato": 0,
        },
    }
    item = origins.comparar(
        [
            _origen(preferred=True, fases=16, modo="manual"),
            _origen(
                origin_id="Origin/2",
                fases=17,
                modo="manual",
            ),
        ],
        fases_por_origen=fases,
    )["seiscomp:000001"]
    assert item["tiene_alternativa_mejor"] is True
    assert item["clasificacion_mejor"] == "mixta"
    assert item["mejor_es_manual"] is False
    assert item["mejor_es_mixta"] is True
    assert item["delta_fases_manuales"] == 0
    assert item["delta_fases_automaticas"] == 1
    assert item["hay_alternativa_manual"] is False
    assert "manual" in item["texto_alerta"]
    assert "automáticas" in item["texto_alerta"]


def test_fase_extra_manual_clasifica_como_manual():
    fases = {
        ("seiscomp:000001", "Origin/1"): {
            "total": 16,
            "manual": 16,
            "automatic": 0,
            "sin_dato": 0,
        },
        ("seiscomp:000001", "Origin/2"): {
            "total": 17,
            "manual": 17,
            "automatic": 0,
            "sin_dato": 0,
        },
    }
    item = origins.comparar(
        [
            _origen(preferred=True, fases=16, modo="manual"),
            _origen(
                origin_id="Origin/2",
                fases=17,
                modo="manual",
            ),
        ],
        fases_por_origen=fases,
    )["seiscomp:000001"]
    assert item["clasificacion_mejor"] == "manual"
    assert item["mejor_es_manual"] is True
    assert item["delta_fases_manuales"] == 1
    assert "fases manuales" in item["texto_alerta"]


def test_leer_usa_fases_para_clasificar_alternativa(tmp_path: Path):
    canonical.escribir_registros(
        canonical.ruta_origenes(tmp_path, "seiscomp"),
        [
            _origen(preferred=True, fases=16, modo="manual"),
            _origen(
                origin_id="Origin/2",
                fases=17,
                modo="manual",
            ),
        ],
    )
    fases = [
        {
            "source_id": "seiscomp",
            "event_id": "seiscomp:000001",
            "origin_id": "Origin/1",
            "network": "C1",
            "station": f"P{i:02d}",
            "location": "",
            "channel": "HHZ",
            "phase": "P",
            "pick_status": "manual",
        }
        for i in range(16)
    ] + [
        {
            "source_id": "seiscomp",
            "event_id": "seiscomp:000001",
            "origin_id": "Origin/2",
            "network": "C1",
            "station": f"P{i:02d}",
            "location": "",
            "channel": "HHZ",
            "phase": "P",
            "pick_status": (
                "automatic" if i == 16 else "manual"
            ),
        }
        for i in range(17)
    ]
    canonical.escribir_registros(
        canonical.ruta_origenes_fases(tmp_path, "seiscomp"),
        fases,
    )
    item = origins.leer(tmp_path, "seiscomp")["seiscomp:000001"]
    assert item["clasificacion_mejor"] == "mixta"
    assert item["mejor_es_manual"] is False


def test_prioridad_media_con_cuatro_fases_mas():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(origin_id="Origin/2", fases=14),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["delta_fases"] == 4
    assert item["prioridad"] == "Media"


def test_no_marca_si_la_alternativa_tiene_menos_fases():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=12),
            _origen(origin_id="Origin/2", fases=10),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["tiene_alternativa_mejor"] is False
    assert item["delta_fases"] == -2
    assert item["mejor_alternativa"]["origin_id"] == "Origin/2"


def test_mejor_alternativa_existe_con_iguales_fases():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(origin_id="Origin/2", fases=10),
        ]
    )
    item = resultado["seiscomp:000001"]
    assert item["tiene_alternativa_mejor"] is False
    assert item["delta_fases"] == 0
    assert item["mejor_alternativa"]["origin_id"] == "Origin/2"


def test_desempata_por_estaciones_usadas():
    resultado = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(origin_id="Origin/2", fases=12, estaciones=9),
            _origen(origin_id="Origin/3", fases=12, estaciones=11),
        ]
    )
    mejor = resultado["seiscomp:000001"]["mejor_alternativa"]
    assert mejor["origin_id"] == "Origin/3"


def test_filas_para_revision_usan_datos_del_evento():
    evento = {
        "event_id": "seiscomp:000001",
        "source_event_id": "csn_sc62026abc",
        "raw_index": 7,
        "event_time": "2026-10-01 00:00:00",
        "latitude": -30.0,
        "longitude": -71.0,
        "depth_km": 30.0,
        "magnitude": 4.5,
        "magnitude_type": "MLv",
        "analyst": "analista",
    }
    comparaciones = origins.comparar(
        [
            _origen(preferred=True, fases=10),
            _origen(origin_id="Origin/2", fases=13),
        ]
    )
    filas = origins.filas_para_revision(comparaciones, [evento])
    assert len(filas) == 1
    assert filas[0]["motivo"] == origins.MOTIVO
    assert filas[0]["fila_catalogo"] == 7
    assert filas[0]["delta_fases"] == 3
    assert filas[0]["origen_alternativo"]["mejor_alternativa"]["origin_id"] == (
        "Origin/2"
    )


def test_filas_para_revision_incluye_alternativas_sin_mejora():
    evento = {
        "event_id": "seiscomp:000001",
        "source_event_id": "csn_sc62026abc",
        "raw_index": 7,
        "event_time": "2026-10-01 00:00:00",
        "latitude": -30.0,
        "longitude": -71.0,
        "depth_km": 30.0,
        "magnitude": 4.5,
        "magnitude_type": "MLv",
        "analyst": "analista",
    }
    comparaciones = origins.comparar(
        [
            _origen(preferred=True, fases=14),
            _origen(origin_id="Origin/2", fases=10),
        ]
    )
    assert origins.filas_para_revision(comparaciones, [evento]) == []
    filas = origins.filas_para_revision(
        comparaciones, [evento], incluir_todas=True
    )
    assert len(filas) == 1
    assert filas[0]["origen_alternativo"]["tiene_alternativa_mejor"] is False
    assert filas[0]["texto_motivo"] == "Soluciones alternativas disponibles"


def test_extension_canonica_de_origenes(tmp_path: Path):
    source = "seiscomp"
    canonical.escribir_registros(
        canonical.ruta_canonica(tmp_path, source),
        [
            {
                "source_id": source,
                "event_id": "seiscomp:000001",
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 4.5,
                "magnitude_type": "MLv",
                "source_event_id": "csn_sc62026abc",
                "raw_index": 0,
            }
        ],
    )
    ruta = tmp_path / "datos" / "origenes.csv"
    ruta.parent.mkdir(parents=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(
            [
                "id_evento",
                "id_origen",
                "es_preferida",
                "ot_utc",
                "latitud",
                "longitud",
                "profundidad_km",
                "fases_usadas",
                "estaciones_usadas",
                "fases_asociadas",
                "rms",
                "azgap",
                "estatus",
                "modo_evaluacion",
                "agencia",
                "operador",
                "region",
                "magnitud",
                "tipo_magnitud",
                "estaciones_magnitud",
                "estado_magnitud",
                "autor_magnitud",
                "magnitudes",
                "base_datos",
            ]
        )
        escritor.writerow(
            [
                "csn_sc62026abc",
                "Origin/1",
                "True",
                "2026-10-01 00:00:00",
                "-30.0",
                "-71.0",
                "30.0",
                "10",
                "8",
                "12",
                "0.3",
                "120",
                "confirmed",
                "manual",
                "CSN",
                "analista",
                "Chile",
                "4.5",
                "MLv",
                "7",
                "confirmed",
                "analista",
                "MLv 4.50 (7 est.)",
                "seiscomp2",
            ]
        )
    canonical.escribir_extensiones(
        tmp_path,
        source,
        "local_export",
        {"origenes": ruta},
    )
    origenes = canonical.leer_origenes(tmp_path, source)
    assert len(origenes) == 1
    assert origenes[0]["event_id"] == "seiscomp:000001"
    assert origenes[0]["is_preferred"] is True
    assert origenes[0]["used_phase_count"] == 10
    assert origenes[0]["magnitude_type"] == "MLv"


def test_extension_canonica_de_fases_por_origen(tmp_path: Path):
    source = "seiscomp"
    canonical.escribir_registros(
        canonical.ruta_canonica(tmp_path, source),
        [
            {
                "source_id": source,
                "event_id": "seiscomp:000001",
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 4.5,
                "source_event_id": "csn_sc62026abc",
                "origin_id": "Origin/1",
                "raw_index": 0,
            }
        ],
    )
    ruta = tmp_path / "datos" / "origenes_fases.csv"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        "id_evento,id_origen,red,estacion,loc,cha,fase,modo_pick\n"
        "csn_sc62026abc,Origin/1,C1,MG04,00,HHZ,P,manual\n"
        "csn_sc62026abc,Origin/2,C1,MG04,00,HHN,S,automatic\n",
        encoding="utf-8",
    )
    canonical.escribir_extensiones(
        tmp_path,
        source,
        "local_export",
        {"origenes_fases": ruta},
    )
    fases = canonical.leer_origenes_fases(tmp_path, source)
    assert len(fases) == 2
    assert fases[0]["event_id"] == "seiscomp:000001"
    assert fases[0]["phase"] == "P"
    assert fases[0]["pick_status"] == "manual"
    filtradas = canonical.leer_origenes_fases_eventos(
        tmp_path, source, ["seiscomp:000001"]
    )
    assert len(filtradas) == 2
