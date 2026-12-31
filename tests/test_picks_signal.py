"""Pruebas de la confirmación de señal de estaciones sin aportar."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from app.domain.catalogs import canonical
from app.services import availability, picks_coverage, picks_signal


def _evento(event_id: str = "seiscomp:000001") -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": event_id,
        "source_event_id": f"src-{event_id}",
        "event_time": "2026-01-01 00:00:00",
        "latitude": -30.0,
        "longitude": -71.0,
        "depth_km": 30.0,
        "magnitude": 4.0,
        "analyst": "ana",
        "raw_index": 0,
        "origin_quality": {"used_station_count": 3},
    }


def _arribo(
    station: str,
    lat: float,
    *,
    segundos: int,
    usada: bool = True,
    fase: str = "P",
) -> dict:
    hora = f"2026-01-01 00:00:{segundos:02d}"
    return {
        "source_id": "seiscomp",
        "event_id": "seiscomp:000001",
        "network": "C1",
        "station": station,
        "location": "",
        "channel": "HNZ",
        "phase": fase,
        "pick_time": hora,
        "is_used_in_solution": usada,
        "weight": 1.0 if usada else 0.0,
        "station_latitude": lat,
        "station_longitude": -71.0,
    }


def _detalle_candidata(
    station: str = "CAND",
    *,
    distancia: float = 80.0,
) -> list[dict]:
    return [
        {
            "tipo": "sin_picar",
            "network": "C1",
            "station": station,
            "location": "",
            "channel": "HNZ",
            "distance_km": distancia,
            "streams": [f"C1.{station}..HNZ"],
        }
    ]


def _respuesta(
    station: str,
    *,
    clasificacion: str = "senal_detectada",
    racha: float = 1.0,
    status: str = "CON_DATOS",
) -> dict:
    return {
        "resultados": [
            {
                "stream": f"C1.{station}..HNZ",
                "station": f"AVAIL C1.{station}..HNZ",
                "status": status,
                "clasificacion": clasificacion,
                "sta_lta_racha_s": racha,
            }
        ]
    }


def _respuesta_con_s(
    station: str,
    *,
    s_sta: float | None = 8.0,
    s_racha: float = 1.0,
    sp_observado: float | None = 20.0,
    sp_esperado: float | None = 20.0,
) -> dict:
    respuesta = _respuesta(station)
    item = respuesta["resultados"][0]
    item["s_sta_lta_max"] = s_sta
    item["s_sta_lta_racha_s"] = s_racha
    item["s_p_observado_s"] = sp_observado
    item["s_p_esperado_s"] = sp_esperado
    return respuesta


def _tres_picks() -> list[dict]:
    return [
        _arribo("R1", -30.1, segundos=5),
        _arribo("R2", -30.2, segundos=8),
        _arribo("R3", -30.3, segundos=11),
    ]


def test_analizar_evento_exige_dos_bandas():
    respuesta = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta(
            "CAND",
            clasificacion=(
                "senal_detectada"
                if payload["band"] in ([1.0, 5.0], [1.0, 10.0])
                else "sin_senal"
            ),
            racha=1.0 if payload["band"] != [2.0, 15.0] else 0.1,
        ),
    )
    assert respuesta["senal_estado"] == "analizado"
    assert respuesta["senal_n"] == 1
    assert "C1.CAND" in respuesta["senal_estaciones"]


def test_candidatos_prioriza_verticales_de_mayor_frecuencia():
    evento = _evento()
    detalle = [
        {
            "tipo": "sin_picar",
            "network": "C",
            "station": "GO02",
            "location": "",
            "channel": "LHZ",
            "distance_km": 22.2,
            "streams": ["C.GO02..LHZ", "C.GO02..BHZ"],
        }
    ]
    picks = picks_signal._picks_evento(evento, _tres_picks())
    intercepto, pendiente = picks_signal._ajuste(evento, picks)
    candidatos = picks_signal._candidatos(
        evento, detalle, intercepto, pendiente, 10
    )
    assert [item["stream"] for item in candidatos] == [
        "C.GO02..BHZ",
        "C.GO02..LHZ",
        "C.GO02..BHE",
    ]
    assert [item["componente"] for item in candidatos] == [
        "vertical",
        "vertical",
        "horizontal",
    ]


def test_candidatos_limita_por_estacion_y_reserva_horizontal():
    evento = _evento()
    detalle = [
        {
            "tipo": "sin_picar",
            "network": "C1",
            "station": "CERCA",
            "location": "",
            "channel": "HNZ",
            "distance_km": 50.0,
            "streams": [
                "C1.CERCA..LHZ",
                "C1.CERCA..BHZ",
                "C1.CERCA..HNZ",
                "C1.CERCA..HNE",
                "C1.CERCA..HNN",
            ],
        },
        {
            "tipo": "sin_picar",
            "network": "C1",
            "station": "LEJOS",
            "location": "",
            "channel": "HNZ",
            "distance_km": 100.0,
            "streams": ["C1.LEJOS..HNZ"],
        },
    ]
    picks = picks_signal._picks_evento(evento, _tres_picks())
    intercepto, pendiente = picks_signal._ajuste(evento, picks)
    candidatos = picks_signal._candidatos(
        evento, detalle, intercepto, pendiente, 1
    )
    assert {item["etiqueta"] for item in candidatos} == {"C1.CERCA"}
    assert [item["stream"] for item in candidatos] == [
        "C1.CERCA..HNZ",
        "C1.CERCA..BHZ",
        "C1.CERCA..HNE",
    ]


def test_candidatos_incluye_horizontal_en_estacion_de_un_vertical():
    evento = _evento()
    detalle = [
        {
            "tipo": "no_usada",
            "network": "C1",
            "station": "BO02",
            "location": "",
            "channel": "HHZ",
            "distance_km": 101.7,
            "streams": ["C1.BO02..HHZ"],
        }
    ]
    picks = picks_signal._picks_evento(evento, _tres_picks())
    intercepto, pendiente = picks_signal._ajuste(evento, picks)
    candidatos = picks_signal._candidatos(
        evento, detalle, intercepto, pendiente, 10
    )
    assert [item["stream"] for item in candidatos] == [
        "C1.BO02..HHZ",
        "C1.BO02..HHE",
        "C1.BO02..HHN",
    ]
    assert [item["componente"] for item in candidatos] == [
        "vertical",
        "horizontal",
        "horizontal",
    ]


def test_analizar_evento_usa_el_vertical_con_datos():
    evento = _evento()
    detalle = [
        {
            "tipo": "sin_picar",
            "network": "C",
            "station": "GO02",
            "location": "",
            "channel": "LHZ",
            "distance_km": 22.2,
            "streams": ["C.GO02..LHZ", "C.GO02..BHZ"],
        }
    ]

    def falso(payload):
        resultados = []
        for candidato in payload["candidates"]:
            con_datos = candidato["stream"].endswith("BHZ")
            resultados.append(
                {
                    "stream": candidato["stream"],
                    "station": candidato["station"],
                    "status": "CON_DATOS" if con_datos else "SIN_DATOS",
                    "clasificacion": (
                        "senal_detectada" if con_datos else "sin_datos"
                    ),
                    "sta_lta_racha_s": 1.0 if con_datos else 0.0,
                }
            )
        return {"resultados": resultados}

    resultado = picks_signal.analizar_evento(
        evento,
        detalle,
        _tres_picks(),
        correlacionar_fn=falso,
    )
    assert resultado["senal_estado"] == "analizado"
    assert resultado["senal_n"] == 1
    assert "C.GO02" in resultado["senal_estaciones"]


def test_analizar_evento_confirma_p_mas_s_con_horizontal():
    evento = _evento()
    detalle = [
        {
            "tipo": "no_usada",
            "network": "C1",
            "station": "BO02",
            "location": "",
            "channel": "HHZ",
            "distance_km": 101.7,
            "streams": ["C1.BO02..HHZ"],
        }
    ]

    def falso(payload):
        resultados = []
        for candidato in payload["candidates"]:
            stream = candidato["stream"]
            vertical = stream.endswith("Z")
            resultados.append(
                {
                    "stream": stream,
                    "station": candidato["station"],
                    "status": "CON_DATOS",
                    "clasificacion": (
                        "senal_detectada" if vertical else "senal_debil"
                    ),
                    "sta_lta_max": 14.0 if vertical else 1.0,
                    "sta_lta_racha_s": 1.0 if vertical else 0.0,
                    "s_sta_lta_max": 0.7 if vertical else 8.0,
                    "s_sta_lta_racha_s": 0.0 if vertical else 1.0,
                    "s_p_observado_s": 15.5,
                    "s_p_esperado_s": 13.7,
                }
            )
        return {"resultados": resultados}

    resultado = picks_signal.analizar_evento(
        evento, detalle, _tres_picks(), correlacionar_fn=falso
    )

    detalle_senal = resultado["detalle"]
    assert resultado["senal_n"] == 1
    assert "C1.BO02" in detalle_senal["claras"]
    assert "C1.BO02" not in detalle_senal["solo_p"]
    assert detalle_senal["claras"]["C1.BO02"]
    componentes = {
        info.get("componente")
        for bandas in detalle_senal["metricas"].values()
        for info in bandas.values()
    }
    assert "horizontal" in componentes
    assert "vertical" in componentes


def test_analizar_evento_sin_s_horizontal_queda_solo_p():
    evento = _evento()
    detalle = [
        {
            "tipo": "no_usada",
            "network": "C1",
            "station": "BO02",
            "location": "",
            "channel": "HHZ",
            "distance_km": 101.7,
            "streams": ["C1.BO02..HHZ"],
        }
    ]

    def falso(payload):
        resultados = []
        for candidato in payload["candidates"]:
            stream = candidato["stream"]
            vertical = stream.endswith("Z")
            resultados.append(
                {
                    "stream": stream,
                    "station": candidato["station"],
                    "status": "CON_DATOS",
                    "clasificacion": (
                        "senal_detectada" if vertical else "sin_senal"
                    ),
                    "sta_lta_max": 14.0 if vertical else 1.0,
                    "sta_lta_racha_s": 1.0 if vertical else 0.0,
                    "s_sta_lta_max": 0.7,
                    "s_sta_lta_racha_s": 0.0,
                    "s_p_observado_s": None,
                    "s_p_esperado_s": None,
                }
            )
        return {"resultados": resultados}

    resultado = picks_signal.analizar_evento(
        evento, detalle, _tres_picks(), correlacionar_fn=falso
    )

    assert resultado["senal_n"] == 0
    assert "C1.BO02" in resultado["detalle"]["solo_p"]
    assert "C1.BO02" not in resultado["detalle"]["claras"]


def test_timezone_normaliza_horas_utc_sin_desplazarlas(app):
    assert (
        picks_signal._a_utc_texto("2026-12-03 15:53:29")
        == "2026-12-03T15:53:29+00:00"
    )
    assert (
        picks_signal._a_utc_texto("2026-12-03 15:53:39.365741")
        == "2026-12-03T15:53:39.365741+00:00"
    )
    assert (
        picks_signal._a_utc_texto("2026-12-31 14:47:24.860000")
        == "2026-12-31T14:47:24.860000+00:00"
    )
    assert (
        picks_signal._a_utc_texto("2026-12-03T12:53:29-03:00")
        == "2026-12-03T15:53:29+00:00"
    )


def test_payload_usa_utc_en_referencia_y_candidatas(app):
    payload = picks_signal._payload(
        {
            "stream": "C1.BO02..HHZ",
            "pick_time": "2026-12-03 15:53:39.365741",
            "distance_km": 101.7,
        },
        [
            {
                "stream": "C1.BO01..HHZ",
                "station": "AVAIL C1.BO01..HHZ",
                "distance_km": 95.6,
                "expected_time": "2026-12-03 15:53:41.000000",
                "expected_s_time": "2026-12-03 15:53:54.000000",
            }
        ],
        (0.5, 5.0),
    )
    assert payload["reference"]["pick_time"] == (
        "2026-12-03T15:53:39.365741+00:00"
    )
    candidata = payload["candidates"][0]
    assert candidata["expected_time"] == "2026-12-03T15:53:41+00:00"
    assert candidata["expected_s_time"] == "2026-12-03T15:53:54+00:00"


def test_payload_permite_parametros_emergentes(app):
    payload = picks_signal._payload(
        {
            "stream": "C1.BO02..HHZ",
            "pick_time": "2026-12-03 15:53:39.365741",
            "distance_km": 101.7,
        },
        [
            {
                "stream": "C1.BO01..HHZ",
                "station": "AVAIL C1.BO01..HHZ",
                "distance_km": 95.6,
                "expected_time": "2026-12-03 15:53:41.000000",
                "expected_s_time": "2026-12-03 15:53:54.000000",
            }
        ],
        (0.5, 5.0),
        picks_signal.PARAMETROS_EMERGENTE,
    )
    assert payload["sta_s"] == 1.0
    assert payload["lta_s"] == 20.0
    assert payload["sta_lta_min"] == 2.0
    assert payload["sta_lta_persistencia_s"] == 0.2


def test_fusionar_respuestas_prefiere_la_ventana_que_confirma():
    corta = {
        "resultados": [
            {
                "stream": "C1.CAND..HNZ",
                "station": "AVAIL C1.CAND..HNZ",
                "status": "CON_DATOS",
                "clasificacion": "sin_senal",
                "sta_lta_max": 2.9,
                "sta_lta_racha_s": 0.1,
                "s_sta_lta_max": 1.0,
                "s_sta_lta_racha_s": 0.0,
            }
        ]
    }
    emergente = {
        "resultados": [
            {
                "stream": "C1.CAND..HNZ",
                "station": "AVAIL C1.CAND..HNZ",
                "status": "CON_DATOS",
                "clasificacion": "senal_detectada",
                "sta_lta_max": 4.0,
                "sta_lta_racha_s": 0.5,
                "s_sta_lta_max": 3.0,
                "s_sta_lta_racha_s": 0.4,
                "s_p_observado_s": 20.0,
                "s_p_esperado_s": 20.0,
            }
        ]
    }
    fusionada = picks_signal._fusionar_respuestas(
        [("corta", corta), ("emergente", emergente)],
        {"C1.CAND..HNZ": False},
    )
    item = fusionada["resultados"][0]
    assert item["_ventana_p"] == "emergente"
    assert item["_ventana_s"] == "emergente"
    assert item["sta_lta_max"] == 4.0
    assert item["s_sta_lta_max"] == 3.0


def test_analizar_evento_usa_ventana_emergente():
    detalle = [
        {
            "tipo": "sin_picar",
            "network": "C1",
            "station": "CAND",
            "location": "",
            "channel": "HNZ",
            "distance_km": 220.0,
            "streams": ["C1.CAND..HNZ"],
        }
    ]

    def falso(payload):
        stream = payload["candidates"][0]["stream"]
        item = {
            "stream": stream,
            "station": payload["candidates"][0]["station"],
            "status": "CON_DATOS",
        }
        if payload.get("sta_s") == 1.0:
            item.update(
                {
                    "clasificacion": "senal_detectada",
                    "sta_lta_max": 4.0,
                    "sta_lta_racha_s": 0.5,
                    "s_sta_lta_max": 3.0,
                    "s_sta_lta_racha_s": 0.4,
                    "s_p_observado_s": 20.0,
                    "s_p_esperado_s": 20.0,
                }
            )
        else:
            item.update(
                {
                    "clasificacion": "sin_senal",
                    "sta_lta_max": 2.8,
                    "sta_lta_racha_s": 0.1,
                    "s_sta_lta_max": 1.0,
                    "s_sta_lta_racha_s": 0.0,
                }
            )
        return {"resultados": [item]}

    resultado = picks_signal.analizar_evento(
        _evento(), detalle, _tres_picks(), correlacionar_fn=falso
    )

    assert resultado["senal_n"] == 1
    assert "C1.CAND" in resultado["detalle"]["claras"]


def test_filas_senal_separa_p_s_solo_p_y_debil():
    filas = picks_signal.filas_senal(
        {
            "claras": {"C1.BUENA": ["1-5", "1-10"]},
            "solo_p": {
                "C1.SOLOP": {
                    "bandas": ["1-5", "1-10"],
                    "s_bandas": [],
                    "motivo": "Sin detección de S",
                }
            },
            "debiles": {"C1.DEBIL": ["1-5"]},
            "dudosas": {},
            "distancias": {
                "C1.BUENA": 10.0,
                "C1.SOLOP": 20.0,
                "C1.DEBIL": 30.0,
            },
            "origenes": {
                "C1.BUENA": "no_usada",
                "C1.SOLOP": "sin_picar",
                "C1.DEBIL": "sin_picar",
            },
            "metricas": {
                "C1.BUENA..HNZ": {
                    "1-5": {
                        "componente": "vertical",
                        "cc_max": 0.9,
                        "sta_lta_max": 12.0,
                        "lag_s": 0.1,
                    }
                },
                "C1.BUENA..HNE": {
                    "1-5": {
                        "componente": "horizontal",
                        "s_sta_lta_max": 9.0,
                        "s_p_observado_s": 13.9,
                        "s_p_esperado_s": 13.5,
                    }
                },
            },
        }
    )
    estados = {fila["etiqueta"]: fila["estado"] for fila in filas}
    assert estados == {
        "C1.BUENA": "P+S",
        "C1.SOLOP": "Solo P",
        "C1.DEBIL": "Débil",
    }
    buena = next(fila for fila in filas if fila["etiqueta"] == "C1.BUENA")
    assert buena["p_canal"] == "HNZ"
    assert buena["s_canal"] == "HNE"
    assert buena["origen"] == "Picada no usada"


def test_candidatos_usa_los_picks_propios_de_una_estacion_no_usada():
    evento = _evento()
    arribo_p = _arribo("BO02", -30.4, segundos=12, usada=False)
    arribo_p["pick_time"] = "2026-01-01 00:00:10.250000"
    arribo_s = _arribo("BO02", -30.4, segundos=22, usada=False, fase="S")
    arribo_s["pick_time"] = "2026-01-01 00:00:19.750000"
    detalle = picks_signal.detalle_ampliado(
        evento,
        [],
        [*_tres_picks(), arribo_p, arribo_s],
        [],
        400.0,
    )
    assert detalle[0]["pick_time"] == "2026-01-01 00:00:10.250000"
    assert detalle[0]["pick_s_time"] == "2026-01-01 00:00:19.750000"
    picks = picks_signal._picks_evento(evento, _tres_picks())
    intercepto, pendiente = picks_signal._ajuste(evento, picks)
    candidatos = picks_signal._candidatos(
        evento, detalle, intercepto, pendiente, 10
    )
    propios = [item for item in candidatos if item["etiqueta"] == "C1.BO02"]
    assert propios
    for candidato in propios:
        assert candidato["expected_time"] == "2026-01-01T00:00:10.250000"
        assert candidato["expected_s_time"] == "2026-01-01T00:00:19.750000"


def test_detalle_ampliado_conserva_horizontales_de_la_estacion():
    evento = _evento()
    fila = {
        "tipo": "sin_picar",
        "network": "C1",
        "station": "B02O",
        "location": "18",
        "channel": "HNZ",
        "distance_km": 58.9,
        "streams": [
            "C1.B02O.18.HNZ",
            "C1.B02O.18.HNN",
            "C1.B02O.18.HNE",
        ],
    }
    detalle = picks_signal.detalle_ampliado(
        evento, [fila], [], [], 400.0
    )
    assert detalle[0]["streams"] == [
        "C1.B02O.18.HNZ",
        "C1.B02O.18.HNN",
        "C1.B02O.18.HNE",
    ]


def test_detalle_ampliado_refresca_detalle_antiguo_con_canonicos():
    evento = _evento()
    base = [
        {
            "tipo": "no_usada",
            "network": "C1",
            "station": "BO02",
            "location": "",
            "channel": "HHZ",
            "distance_km": 101.7,
            "streams": ["C1.BO02..HHZ"],
        }
    ]
    arribo_p = _arribo("BO02", -30.4, segundos=12, usada=False)
    arribo_p["pick_time"] = "2026-01-01 00:00:10.250000"
    arribo_s = _arribo("BO02", -30.4, segundos=22, usada=False, fase="S")
    arribo_s["pick_time"] = "2026-01-01 00:00:19.750000"

    detalle = picks_signal.detalle_ampliado(
        evento, base, [arribo_p, arribo_s], [], 400.0
    )

    assert len(detalle) == 1
    item = detalle[0]
    assert item["tipo"] == "no_usada"
    assert item["pick_time"] == "2026-01-01 00:00:10.250000"
    assert item["pick_s_time"] == "2026-01-01 00:00:19.750000"
    assert item["streams"][0].endswith("Z")
    assert any(stream.endswith(("E", "N")) for stream in item["streams"])


def test_pick_propio_acepta_racha_corta_y_s_horizontal():
    evento = _evento()
    detalle = [
        {
            "tipo": "no_usada",
            "network": "C1",
            "station": "BO02",
            "location": "",
            "channel": "HHZ",
            "distance_km": 101.7,
            "streams": ["C1.BO02..HHZ"],
            "pick_time": "2026-01-01 00:00:10.250000",
            "pick_s_time": "2026-01-01 00:00:19.750000",
        }
    ]

    def falso(payload):
        resultados = []
        for candidato in payload["candidates"]:
            vertical = candidato["stream"].endswith("Z")
            resultados.append(
                {
                    "stream": candidato["stream"],
                    "station": candidato["station"],
                    "status": "CON_DATOS",
                    # La clasificación del sidecar puede ser conservadora por
                    # la racha corta; _combinar usa las métricas del pick
                    # propio.
                    "clasificacion": "sin_senal",
                    "sta_lta_max": 4.2 if vertical else 4.7,
                    "sta_lta_racha_s": 0.38 if vertical else 0.48,
                    "s_sta_lta_max": 1.0 if vertical else 4.6,
                    "s_sta_lta_racha_s": 0.0 if vertical else 0.5,
                    "s_p_observado_s": 9.5,
                    "s_p_esperado_s": 9.5,
                }
            )
        return {"resultados": resultados}

    resultado = picks_signal.analizar_evento(
        evento, detalle, _tres_picks(), correlacionar_fn=falso
    )

    assert resultado["senal_n"] == 1
    assert "C1.BO02" in resultado["detalle"]["claras"]
    assert "C1.BO02" not in resultado["detalle"]["solo_p"]


def test_pasa_tiempo_p_permite_p_tardia_antes_del_s():
    item = {
        "expected_time": "2026-01-01T00:00:00+00:00",
        "sta_lta_time": "2026-01-01T00:00:08.400000+00:00",
        "s_p_esperado_s": 12.7,
    }
    assert picks_signal._pasa_tiempo_p(item, "impulsiva", False)
    item["sta_lta_time"] = "2026-01-01T00:00:12.800000+00:00"
    assert not picks_signal._pasa_tiempo_p(item, "impulsiva", False)
    item["sta_lta_time"] = "2026-01-01T00:00:18.000000+00:00"
    assert not picks_signal._pasa_tiempo_p(item, "impulsiva", False)


def test_analizar_evento_detecta_p_tardia_y_s():
    def falso(payload):
        resultados = []
        for candidato in payload["candidates"]:
            inicio = datetime.fromisoformat(
                candidato["expected_time"].replace("Z", "+00:00")
            )
            fin = datetime.fromisoformat(
                candidato["expected_s_time"].replace("Z", "+00:00")
            )
            s_p = (fin - inicio).total_seconds()
            resultados.append(
                {
                    "stream": candidato["stream"],
                    "station": candidato["station"],
                    "expected_time": candidato["expected_time"],
                    "expected_s_time": candidato["expected_s_time"],
                    "status": "CON_DATOS",
                    "clasificacion": "senal_detectada",
                    "sta_lta_max": 12.0,
                    "sta_lta_racha_s": 1.0,
                    "sta_lta_time": (
                        inicio + timedelta(seconds=8.4)
                    ).isoformat(),
                    "s_sta_lta_max": 8.0,
                    "s_sta_lta_racha_s": 1.0,
                    "s_sta_lta_time": fin.isoformat(),
                    "s_p_observado_s": s_p,
                    "s_p_esperado_s": s_p,
                }
            )
        return {"resultados": resultados}

    resultado = picks_signal.analizar_evento(
        _evento(), _detalle_candidata(), _tres_picks(), correlacionar_fn=falso
    )
    assert resultado["senal_n"] == 1
    assert "C1.CAND" in resultado["detalle"]["claras"]


def test_analizar_evento_detecta_solo_s():
    def falso(payload):
        resultados = []
        for candidato in payload["candidates"]:
            inicio = datetime.fromisoformat(
                candidato["expected_time"].replace("Z", "+00:00")
            )
            fin = datetime.fromisoformat(
                candidato["expected_s_time"].replace("Z", "+00:00")
            )
            s_p = (fin - inicio).total_seconds()
            resultados.append(
                {
                    "stream": candidato["stream"],
                    "station": candidato["station"],
                    "expected_time": candidato["expected_time"],
                    "expected_s_time": candidato["expected_s_time"],
                    "status": "CON_DATOS",
                    "clasificacion": "sin_senal",
                    "sta_lta_max": 0.1,
                    "sta_lta_racha_s": 0.0,
                    "sta_lta_time": inicio.isoformat(),
                    "s_sta_lta_max": 8.0,
                    "s_sta_lta_racha_s": 1.5,
                    "s_sta_lta_time": fin.isoformat(),
                    "s_p_observado_s": None,
                    "s_p_esperado_s": s_p,
                }
            )
        return {"resultados": resultados}

    resultado = picks_signal.analizar_evento(
        _evento(), _detalle_candidata(), _tres_picks(), correlacionar_fn=falso
    )
    assert resultado["senal_n"] == 0
    assert "C1.CAND" in resultado["detalle"]["solo_s"]
    filas = picks_signal.filas_senal(resultado["detalle"])
    fila = next(f for f in filas if f["etiqueta"] == "C1.CAND")
    assert fila["estado"] == "Solo S"


def test_analizar_evento_marca_dudosa_si_solo_un_vertical_detecta():
    evento = _evento()
    detalle = [
        {
            "tipo": "sin_picar",
            "network": "C1",
            "station": "CAND",
            "location": "",
            "channel": "HNZ",
            "distance_km": 80.0,
            "streams": ["C1.CAND..HNZ", "C1.CAND..BHZ"],
        }
    ]

    def falso(payload):
        return {
            "resultados": [
                {
                    "stream": candidato["stream"],
                    "station": candidato["station"],
                    "status": "CON_DATOS",
                    "clasificacion": (
                        "senal_detectada"
                        if candidato["stream"].endswith("HNZ")
                        else "sin_senal"
                    ),
                    "sta_lta_racha_s": (
                        1.0 if candidato["stream"].endswith("HNZ") else 0.0
                    ),
                }
                for candidato in payload["candidates"]
            ]
        }

    resultado = picks_signal.analizar_evento(
        evento, detalle, _tres_picks(), correlacionar_fn=falso
    )

    assert resultado["senal_n"] == 0
    assert resultado["senal_estaciones"] == ""
    assert "C1.CAND" in resultado["detalle"]["dudosas"]
    assert "HNZ" in resultado["detalle"]["dudosas"]["C1.CAND"]["senal"]


def test_analizar_evento_una_banda_no_confirma():
    respuesta = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta(
            "CAND",
            clasificacion=(
                "senal_detectada"
                if payload["band"] == [1.0, 5.0]
                else "sin_senal"
            ),
        ),
    )
    assert respuesta["senal_estado"] == "analizado"
    assert respuesta["senal_n"] == 0


def test_analizar_evento_sin_datos():
    respuesta = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta(
            "CAND", status="SIN_DATOS", clasificacion="sin_datos", racha=0.0
        ),
    )
    assert respuesta["senal_estado"] == "sin_datos"
    assert respuesta["senal_n"] == 0


def test_analizar_evento_sin_arribos_es_sin_datos():
    respuesta = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        [],
        correlacionar_fn=lambda payload: _respuesta("CAND"),
    )
    assert respuesta["senal_estado"] == "sin_datos"


def _preparar_reporte(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [_evento()],
    )
    canonical.escribir_registros(
        canonical.ruta_arribos(workspace, "seiscomp"),
        [
            *_tres_picks(),
            _arribo("R3", -30.3, segundos=12, usada=False, fase="S"),
        ],
    )
    canonical.escribir_registros(
        canonical.ruta_estaciones_sin_arribos(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000001",
                "network": "C1",
                "station": "CAND",
                "location": "",
                "channel": "HNZ",
                "streams": "C1.CAND..HNZ",
                "stream_ids": "C1.CAND..HNZ",
                "station_latitude": -30.4,
                "station_longitude": -71.0,
                "evidence": "NO_CONSULTADO",
                "waveform_status": "NO_CONSULTADO",
            }
        ],
    )
    picks_coverage.generar(workspace, "seiscomp")
    return workspace


def test_analizar_actualiza_el_reporte(tmp_path):
    workspace = _preparar_reporte(tmp_path)
    resultado = picks_signal.analizar(
        workspace,
        "seiscomp",
        correlacionar_fn=lambda payload: _respuesta("CAND"),
    )
    assert resultado["eventos"] == 1
    assert resultado["con_senal"] == 1
    filas = picks_coverage.leer(workspace, "seiscomp")
    assert filas[0]["senal_estado"] == "analizado"
    assert int(filas[0]["senal_n"]) == 1
    assert "C1.CAND" in filas[0]["senal_estaciones"]
    assert filas[0]["senal_actualizado"]


def test_analizar_omite_eventos_ya_analizados(tmp_path):
    workspace = _preparar_reporte(tmp_path)
    picks_coverage.actualizar_senal(
        workspace,
        "seiscomp",
        "seiscomp:000001",
        senal_n=1,
        senal_estaciones="C1.OTRA",
        senal_estado="analizado",
    )
    llamadas = []
    resultado = picks_signal.analizar(
        workspace,
        "seiscomp",
        correlacionar_fn=lambda payload: (
            llamadas.append(payload) or _respuesta("CAND")
        ),
    )
    assert resultado["eventos"] == 0
    assert llamadas == []


def test_analizar_respeta_max_eventos(tmp_path):
    workspace = _preparar_reporte(tmp_path)
    filas = picks_coverage.leer(workspace, "seiscomp")
    assert len(filas) == 1
    resultado = picks_signal.analizar(
        workspace,
        "seiscomp",
        max_eventos=0,
        correlacionar_fn=lambda payload: _respuesta("CAND"),
    )
    assert resultado["eventos"] == 0


def test_analizar_no_marca_evento_si_falla_el_servicio(tmp_path):
    workspace = _preparar_reporte(tmp_path)

    def falla(_payload):
        raise availability.AvailabilityError("servicio no disponible")

    resultado = picks_signal.analizar(
        workspace, "seiscomp", correlacionar_fn=falla
    )
    assert resultado["eventos"] == 0
    assert resultado["errores"] == 1
    filas = picks_coverage.leer(workspace, "seiscomp")
    assert filas[0]["senal_estado"] == "pendiente"


def test_huella_cambia_con_el_evento_y_las_candidatas():
    fila = {
        "evento": "seiscomp:000001",
        "fecha_hora": "2026-01-01 00:00:00",
        "latitud": -30.0,
        "longitud": -71.0,
        "profundidad_km": 30.0,
        "magnitud": 4.0,
        "detalle": _detalle_candidata(),
    }
    base = picks_signal.huella_fila(fila)

    otra_candidata = json.loads(json.dumps(fila))
    otra_candidata["detalle"][0]["distance_km"] = 99.0
    assert picks_signal.huella_fila(otra_candidata) != base

    otro_evento = json.loads(json.dumps(fila))
    otro_evento["fecha_hora"] = "2026-01-01 00:00:01"
    assert picks_signal.huella_fila(otro_evento) != base


def test_guardar_resultado_y_completar_reporte(app, tmp_path):
    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    resultado = {
        "senal_n": 2,
        "senal_estaciones": "C1.CAND (1-5,1-10)",
        "senal_estado": "analizado",
        "detalle": {"candidatas": 1, "claras": {"C1.CAND": ["1-5", "1-10"]}},
    }
    assert picks_signal.guardar_resultado("seiscomp", fila, resultado)

    antes = picks_coverage.leer(workspace, "seiscomp")[0]
    assert antes["senal_estado"] == "pendiente"

    assert picks_signal.completar_reporte(workspace, "seiscomp") == 1
    despues = picks_coverage.leer(workspace, "seiscomp")[0]
    assert despues["senal_estado"] == "analizado"
    assert int(despues["senal_n"]) == 2
    assert "C1.CAND" in despues["senal_estaciones"]


def test_importar_reporte_preserva_el_resultado_tras_regenerar(app, tmp_path):
    workspace = _preparar_reporte(tmp_path)
    picks_coverage.actualizar_senal(
        workspace,
        "seiscomp",
        "seiscomp:000001",
        senal_n=2,
        senal_estaciones="C1.CAND (1-5,1-10)",
        senal_estado="analizado",
    )
    assert picks_signal.importar_reporte(workspace, "seiscomp") == 1

    picks_coverage.generar(workspace, "seiscomp")
    regenerado = picks_coverage.leer(workspace, "seiscomp")[0]
    assert regenerado["senal_estado"] == "pendiente"

    assert picks_signal.completar_reporte(workspace, "seiscomp") == 1
    restaurado = picks_coverage.leer(workspace, "seiscomp")[0]
    assert restaurado["senal_estado"] == "analizado"
    assert int(restaurado["senal_n"]) == 2


def test_mapa_resultados_ignora_una_huella_obsoleta(app, tmp_path):
    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    picks_signal.guardar_resultado(
        "seiscomp",
        fila,
        {
            "senal_n": 1,
            "senal_estaciones": "C1.CAND (1-5,1-10)",
            "senal_estado": "analizado",
            "detalle": {},
        },
    )
    assert picks_signal.mapa_resultados("seiscomp", [fila])

    obsoleta = json.loads(json.dumps(fila))
    obsoleta["detalle"][0]["distance_km"] = 99.0
    assert picks_signal.mapa_resultados("seiscomp", [obsoleta]) == {}


def test_combinar_picks_usa_resultado_persistente(app, tmp_path):
    from app.blueprints.results import _combinar_picks

    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    picks_signal.guardar_resultado(
        "seiscomp",
        fila,
        {
            "senal_n": 2,
            "senal_estaciones": "C1.CAND (1-5,1-10)",
            "senal_estado": "analizado",
            "detalle": {},
        },
    )

    filas: list[dict] = []
    _combinar_picks(filas, workspace, "seiscomp")
    assert filas[0]["picks_senal_estado"] == "analizado"
    assert filas[0]["picks_senal_n"] == 2


def test_guardar_resultado_actualiza_el_mismo_registro(app, tmp_path):
    from sqlalchemy import select

    from app.extensions import db
    from app.models import PicksSignalResult

    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    for senal_n in (1, 3):
        assert picks_signal.guardar_resultado(
            "seiscomp",
            fila,
            {
                "senal_n": senal_n,
                "senal_estaciones": "C1.CAND (1-5,1-10)",
                "senal_estado": "analizado",
                "detalle": {},
            },
        )
    resultados = db.session.scalars(
        select(PicksSignalResult).where(
            PicksSignalResult.event_id == "seiscomp:000001"
        )
    ).all()
    assert len(resultados) == 1
    assert resultados[0].senal_n == 3


def test_anotar_senal_en_el_detalle(app, tmp_path):
    from app.blueprints.results import _anotar_senal

    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    picks_signal.guardar_resultado(
        "seiscomp",
        fila,
        {
            "senal_n": 1,
            "senal_estaciones": "C1.CAND (1-5,1-10)",
            "senal_estado": "analizado",
            "detalle": {
                "candidatas": 2,
                "candidatas_labels": ["C1.CAND", "C1.OTHER"],
                "claras": {"C1.CAND": ["1-5", "1-10"]},
            },
        },
    )
    revision = {
        "fuente": "seiscomp",
        "evento": {"event_id": "seiscomp:000001"},
        "sin_arribos": [
            {"red": "C1", "estacion": "CAND"},
            {"red": "C1", "estacion": "OTHER"},
        ],
        "columnas_sin_arribos": [("formas_onda", "Formas de onda")],
    }
    _anotar_senal(workspace, revision)

    assert revision["senal"]["n"] == 1
    assert [item["texto"] for item in revision["senal"]["fases_no_usadas"]] == [
        "C1.R3 S"
    ]
    assert revision["sin_arribos"][0]["senal"].startswith("Clara")
    assert revision["sin_arribos"][1]["senal"] == "Sin señal clara"
    assert ("senal", "Señal") in revision["columnas_sin_arribos"]


def test_anotar_senal_marca_grupos_y_la_referencia(app, tmp_path):
    from app.blueprints.results import _anotar_senal

    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    picks_signal.guardar_resultado(
        "seiscomp",
        fila,
        {
            "senal_n": 1,
            "senal_estaciones": "C1.CAND (2-15,3-10)",
            "senal_estado": "analizado",
            "detalle": {
                "candidatas": 2,
                "candidatas_labels": ["C1.CAND", "C1.OTHER"],
                "claras": {"C1.CAND": ["2-15", "3-10"]},
                "referencia": "C1.REF..HNZ",
            },
        },
    )
    revision = {
        "fuente": "seiscomp",
        "evento": {"event_id": "seiscomp:000001"},
        "sin_arribos": [],
        "grupos": [
            {
                "red": "C1",
                "estacion": "REF",
                "no_usadas": 0,
                "usadas": 1,
                "total": 1,
            },
            {
                "red": "C1",
                "estacion": "CAND",
                "no_usadas": 1,
                "usadas": 0,
                "total": 1,
            },
        ],
        "columnas_sin_arribos": [("formas_onda", "Formas de onda")],
    }

    _anotar_senal(workspace, revision)

    assert revision["senal"]["referencia"] == "C1.REF"
    assert revision["grupos"][0]["senal"] == "Referencia"
    assert revision["grupos"][1]["senal"].startswith("Clara")


def test_anotar_senal_marca_grupo_dudoso(app, tmp_path):
    from app.blueprints.results import _anotar_senal

    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    picks_signal.guardar_resultado(
        "seiscomp",
        fila,
        {
            "senal_n": 0,
            "senal_estaciones": "",
            "senal_estado": "analizado",
            "detalle": {
                "candidatas": 1,
                "candidatas_labels": ["C1.CAND"],
                "claras": {},
                "dudosas": {
                    "C1.CAND": {
                        "senal": "Dudosa: solo HNZ; BHZ sin señal"
                    }
                },
            },
        },
    )
    revision = {
        "fuente": "seiscomp",
        "evento": {"event_id": "seiscomp:000001"},
        "sin_arribos": [],
        "grupos": [
            {
                "red": "C1",
                "estacion": "CAND",
                "no_usadas": 1,
                "usadas": 0,
                "total": 1,
            }
        ],
    }

    _anotar_senal(workspace, revision)

    assert revision["grupos"][0]["senal"].startswith("Dudosa")
    assert revision["grupos"][0]["_senal_clase"] == "text-bg-warning text-dark"


def test_analizar_guarda_el_resultado_en_la_base(app, tmp_path):
    from sqlalchemy import select

    from app.extensions import db
    from app.models import PicksSignalResult

    workspace = _preparar_reporte(tmp_path)
    resultado = picks_signal.analizar(
        workspace,
        "seiscomp",
        correlacionar_fn=lambda payload: _respuesta("CAND"),
    )
    assert resultado["eventos"] == 1
    guardados = db.session.scalars(
        select(PicksSignalResult).where(
            PicksSignalResult.event_id == "seiscomp:000001"
        )
    ).all()
    assert len(guardados) == 1
    assert guardados[0].estado == "analizado"
    assert guardados[0].senal_n == 1


def test_analizar_informa_el_progreso(tmp_path):
    workspace = _preparar_reporte(tmp_path)
    avances = []
    picks_signal.analizar(
        workspace,
        "seiscomp",
        correlacionar_fn=lambda payload: _respuesta("CAND"),
        progreso=lambda indice, total, evento: avances.append(
            (indice, total, evento)
        ),
    )
    assert avances == [(1, 1, "seiscomp:000001")]


def test_payload_incluye_tiempo_esperado_por_distancia_hipocentral(tmp_path):
    workspace = _preparar_reporte(tmp_path)
    capturado = {}

    def falso(payload):
        capturado.update(payload)
        return _respuesta("CAND")

    picks_signal.analizar(workspace, "seiscomp", correlacionar_fn=falso)
    candidata = capturado["candidates"][0]
    assert candidata["station"] == "AVAIL C1.CAND..HNZ"
    assert candidata["expected_time"]
    assert candidata["expected_s_time"]
    assert candidata["expected_s_time"] > candidata["expected_time"]
    assert json.loads(json.dumps(capturado)) == capturado


def test_detalle_ampliado_incluye_sin_picar_y_no_usada_hasta_el_radio():
    evento = _evento()
    base = _detalle_candidata("CERCANA", distancia=50.0)
    arribos = [
        _arribo("LEJANA", -32.7, segundos=30, usada=False),
    ]
    sin_arribos = [
        {
            "network": "C1",
            "station": "SINPICAR",
            "location": "",
            "channel": "HNZ",
            "streams": "C1.SINPICAR..HNZ",
            "station_latitude": -31.8,
            "station_longitude": -71.0,
            "evidence": "NO_CONSULTADO",
            "waveform_status": "NO_CONSULTADO",
        }
    ]

    detalle = picks_signal.detalle_ampliado(
        evento, base, arribos, sin_arribos, 400
    )

    etiquetas = [item["station"] for item in detalle]
    assert etiquetas == ["CERCANA", "SINPICAR", "LEJANA"]
    origenes = {item["station"]: item["tipo"] for item in detalle}
    assert origenes["CERCANA"] == "sin_picar"
    assert origenes["SINPICAR"] == "sin_picar"
    assert origenes["LEJANA"] == "no_usada"
    assert detalle[0]["distance_km"] < detalle[1]["distance_km"]

    solo_250 = picks_signal.detalle_ampliado(
        evento, base, arribos, sin_arribos, 250
    )
    assert [item["station"] for item in solo_250] == [
        "CERCANA",
        "SINPICAR",
    ]


def test_referencia_prioriza_estacion_usada_y_deja_la_no_usada_como_candidata():
    evento = _evento()
    detalle = _detalle_candidata("CERCANA", distancia=10.0)
    detalle[0]["tipo"] = "no_usada"
    picks = [
        _arribo("CERCANA", -30.05, segundos=5, usada=False),
        _arribo("USADA", -30.5, segundos=10, usada=True),
        _arribo("USADA2", -30.6, segundos=12, usada=True),
    ]
    capturado = {}

    def falso(payload):
        capturado["reference"] = payload["reference"]["stream"]
        return _respuesta("CERCANA")

    resultado = picks_signal.analizar_evento(
        evento, detalle, picks, correlacionar_fn=falso
    )

    assert capturado["reference"] == "C1.USADA..HNZ"
    assert "C1.CERCANA" in resultado["detalle"]["claras"]
    assert resultado["detalle"]["origenes"]["C1.CERCANA"] == "no_usada"


def test_senal_debil_no_cuenta_como_clara_pero_queda_en_el_detalle():
    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta(
            "CAND", clasificacion="senal_debil", racha=0.0
        ),
    )

    assert resultado["senal_n"] == 0
    assert resultado["senal_estaciones"] == ""
    assert len(resultado["detalle"]["debiles"]["C1.CAND"]) >= 2
    assert resultado["detalle"]["origenes"]["C1.CAND"] == "sin_picar"


def test_analizar_evento_informa_referencia_banda_y_paso():
    fases = []
    picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta("CAND"),
        progreso=lambda fase, paso, total: fases.append(
            (fase, paso, total)
        ),
    )

    assert any(
        "Referencia 1/1" in fase and "banda 1/6" in fase
        for fase, _paso, _total in fases
    )
    assert any("emergente" in fase for fase, _paso, _total in fases)
    assert any(
        paso == total_pasos and total_pasos == 12
        for _fase, paso, total_pasos in fases
        if total_pasos is not None
    )


def test_distancias_canonicas_incluye_estaciones_y_usa_coordenadas(
    tmp_path,
):
    workspace = _preparar_reporte(tmp_path)
    canonical.escribir_registros(
        canonical.ruta_arribos(workspace, "seiscomp"),
        [
            *_tres_picks(),
            _arribo("LEJANA", -32.7, segundos=30, usada=False),
        ],
    )

    distancias = picks_signal.distancias_canonicas(
        workspace, "seiscomp"
    )["seiscomp:000001"]

    assert "C1.CAND" in distancias
    assert 30 < distancias["C1.CAND"] < 60
    assert 250 < distancias["C1.LEJANA"] < 350


def test_detalle_ui_resume_metricas_por_estacion():
    detalle = {
        "claras": {"C1.X": ["1-10"]},
        "metricas": {
            "C1.X..HNZ": {
                "1-10": {
                    "cc_max": 0.72,
                    "lag_s": 1.23,
                    "sta_lta_max": 8.4,
                    "motivo": "Correlación y STA/LTA.",
                },
                "2-15": {
                    "cc_max": -0.2,
                    "lag_s": -3.0,
                    "sta_lta_max": 12.0,
                    "motivo": "STA/LTA sobre el umbral.",
                },
            }
        },
    }

    resumen = picks_signal.detalle_ui(detalle)["metricas"]["C1.X"]

    assert resumen["cc_max"] == 0.72
    assert resumen["lag_s"] == 1.23
    assert resumen["sta_lta_max"] == 12.0
    assert resumen["banda"] == "1-10"


def test_origen_no_usada_incluye_tipo_de_pick_y_ruido():
    detalle = {
        "claras": {"C1.X": ["1-5", "1-10"]},
        "origenes": {"C1.X": "no_usada"},
        "origenes_detalle": {
            "C1.X": {
                "origen": "no_usada",
                "pick_status": "automatic",
                "pick_method": "AIC",
                "pick_author": "scautopic2",
            }
        },
        "metricas": {
            "C1.X..HHZ": {
                "1-5": {
                    "componente": "vertical",
                    "sta_lta_max": 8.0,
                    "espectral": {
                        "p_snr_db": 12.0,
                        "ruido_planitud": 0.69,
                        "ruido_entropia": 0.92,
                        "ruido_potencia": 2644.0,
                    },
                }
            }
        },
    }
    fila = picks_signal.filas_senal(detalle)[0]
    assert fila["origen"] == "Picada no usada · Automática (AIC)"
    assert "Tipo de pick: automatic" in fila["origen_titulo"]
    assert "Método: AIC" in fila["origen_titulo"]
    assert "Autor: scautopic2" in fila["origen_titulo"]
    assert fila["ruido_texto"] == "plan. 0.69 · ent. 0.92"
    assert "Planitud 0.69" in fila["ruido_titulo"]
    assert "Entropía 0.92" in fila["ruido_titulo"]


def test_detalle_ampliado_propaga_metadatos_del_pick():
    evento = _evento()
    arribo_p = _arribo("PB20", -30.4, segundos=12, usada=False)
    arribo_p.update(
        {
            "pick_time": "2026-01-01 00:00:10.250000",
            "pick_status": "automatic",
            "pick_method": "AIC",
            "pick_author": "scautopic2",
        }
    )
    detalle = picks_signal.detalle_ampliado(
        evento,
        [],
        [*_tres_picks(), arribo_p],
        [],
        400.0,
    )
    item = next(item for item in detalle if item["station"] == "PB20")
    assert item["tipo"] == "no_usada"
    assert item["pick_status"] == "automatic"
    assert item["pick_method"] == "AIC"
    assert item["pick_author"] == "scautopic2"

    resultado = picks_signal.analizar_evento(
        evento,
        detalle,
        [*_tres_picks(), arribo_p],
        correlacionar_fn=lambda payload: _respuesta_con_s("PB20"),
    )
    info = resultado["detalle"]["origenes_detalle"]["C1.PB20"]
    assert info == {
        "origen": "no_usada",
        "pick_status": "automatic",
        "pick_method": "AIC",
        "pick_author": "scautopic2",
    }


def test_resumen_metricas_incluye_evidencia_espectral():
    espectral = {
        "p_snr_db": 12.34,
        "p_entropia": 0.61,
        "p_planitud": 0.22,
        "p_frecuencia_dominante_hz": 4.2,
        "p_ancho_banda_hz": 2.1,
        "p_concentracion": 0.31,
        "s_snr_db": 7.8,
        "s_entropia": 0.68,
        "s_planitud": 0.18,
        "s_frecuencia_dominante_hz": 5.1,
        "s_ancho_banda_hz": 2.7,
        "s_concentracion": 0.25,
        "coherencia_ref": 0.74,
        "similitud_espectral_ref": 0.86,
        "ruido_planitud": 0.42,
        "ruido_entropia": 0.88,
        "ruido_concentracion": 0.05,
        "ruido_pendiente_espectral": -1.1,
        "ruido_potencia": 0.0004,
    }
    detalle = {
        "claras": {"C1.X": ["1-10", "2-15"]},
        "distancias": {"C1.X": 30.0},
        "origenes": {"C1.X": "sin_picar"},
        "metricas": {
            "C1.X..HNZ": {
                "1-10": {
                    "componente": "vertical",
                    "sta_lta_max": 6.0,
                    "espectral": {**espectral, "p_snr_db": 8.0},
                },
                "2-15": {
                    "componente": "vertical",
                    "sta_lta_max": 9.0,
                    "espectral": espectral,
                },
            }
        },
    }

    resumen = picks_signal.detalle_ui(detalle)["metricas"]["C1.X"]
    assert resumen["p_espectral_snr_db"] == 12.34
    assert resumen["p_espectral_banda"] == "2-15"
    assert resumen["p_espectral_entropia"] == 0.61
    assert resumen["s_espectral_snr_db"] == 7.8
    assert resumen["s_espectral_ancho_banda_hz"] == 2.7
    assert resumen["coherencia_ref"] == 0.74
    assert resumen["similitud_espectral_ref"] == 0.86
    assert resumen["p_vertical_max"] == 12.34
    assert resumen["p_vertical_pos"] == 2
    assert resumen["p_vertical_n"] == 2
    assert resumen["p_horizontal_n"] == 0
    assert resumen["componentes_p_pos"] == 1
    assert resumen["p_planitud_min"] == 0.22
    assert resumen["ruido_planitud_min"] == 0.42
    assert resumen["ruido_planitud_median"] == 0.42
    assert resumen["ruido_entropia_median"] == 0.88
    assert resumen["ruido_concentracion_median"] == 0.05
    assert resumen["ruido_pendiente_espectral_median"] == -1.1
    assert resumen["ruido_potencia_max"] == 0.0004
    assert resumen["ruido_potencia_median"] == 0.0004

    filas = picks_signal.filas_senal(detalle)
    fila = next(item for item in filas if item["etiqueta"] == "C1.X")
    assert fila["p_espectral_snr_db"] == 12.34
    assert fila["s_espectral_snr_db"] == 7.8
    assert fila["coherencia_ref"] == 0.74
    assert fila["p_vertical_max"] == 12.34
    assert fila["p_vertical_pos"] == 2
    assert fila["ruido_planitud_median"] == 0.42
    assert fila["ruido_entropia_median"] == 0.88
    assert fila["ruido_texto"] == "plan. 0.42 · ent. 0.88"
    assert "Diagnóstico de ruido" in fila["ruido_titulo"]


def test_combinar_conserva_metricas_espectrales():
    def respuesta(payload):
        datos = _respuesta_con_s("CAND")
        datos["resultados"][0]["espectral"] = {
            "p_snr_db": 11.5,
            "p_entropia": 0.55,
            "coherencia_ref": 0.7,
        }
        return datos

    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=respuesta,
    )

    assert resultado["senal_n"] == 1
    metricas = resultado["detalle"]["metricas"]["C1.CAND..HNZ"]
    assert metricas
    assert any(
        (info.get("espectral") or {}).get("p_snr_db") == 11.5
        for info in metricas.values()
    )
    resumen = picks_signal.detalle_ui(resultado["detalle"])["metricas"]
    assert resumen["C1.CAND"]["p_espectral_snr_db"] == 11.5
    assert resumen["C1.CAND"]["coherencia_ref"] == 0.7


def test_confirmacion_espectral_por_planitud():
    assert picks_signal._confirma_espectral_por_planitud(
        {"s_planitud_min": 0.06, "p_vertical_pos": 5}
    )
    assert picks_signal._confirma_espectral_por_planitud(
        {"s_planitud_min": 0.04, "p_vertical_pos": 0}
    )
    assert not picks_signal._confirma_espectral_por_planitud(
        {"s_planitud_min": 0.04, "p_vertical_pos": 5}
    )
    assert not picks_signal._confirma_espectral_por_planitud(
        {"s_planitud_min": 0.01, "p_vertical_pos": 0}
    )
    assert not picks_signal._confirma_espectral_por_planitud({})


def test_rescate_espectral_de_p_y_s():
    resumen_s = {
        "s_planitud_min": 0.12,
        "s_planitud_median": 0.55,
        "p_planitud_min": 0.08,
        "p_vertical_max": 1.5,
        "p_horizontal_max": 4.5,
        "p_vertical_pos": 2,
        "p_horizontal_pos": 4,
    }
    assert picks_signal._rescata_p_espectral(resumen_s)
    assert not picks_signal._rescata_p_espectral(
        {**resumen_s, "p_horizontal_max": 2.0}
    )
    assert not picks_signal._rescata_p_espectral(
        {**resumen_s, "p_planitud_min": 0.01}
    )

    resumen_p = {
        "s_planitud_min": 0.04,
        "s_planitud_median": 0.65,
        "p_vertical_pos": 0,
        "p_horizontal_pos": 5,
    }
    assert picks_signal._rescata_s_espectral(resumen_p)
    assert not picks_signal._rescata_s_espectral(
        {**resumen_p, "p_vertical_pos": 0, "p_horizontal_pos": 0}
    )
    assert not picks_signal._rescata_s_espectral(
        {**resumen_p, "s_planitud_median": 0.2}
    )
    debil_positiva = {
        **resumen_p,
        "s_vertical_pos": 5,
        "s_horizontal_pos": 1,
        "s_vertical_median": 0.7,
        "s_horizontal_median": -0.8,
        "p_vertical_max": 2.0,
        "p_horizontal_max": 2.0,
    }
    assert not picks_signal._rescata_s_espectral(debil_positiva)
    assert picks_signal._rescata_s_espectral(
        {**debil_positiva, "s_vertical_median": 3.5}
    )
    assert picks_signal._rescata_s_espectral(
        {**debil_positiva, "p_horizontal_max": 12.0}
    )


def test_confirma_p_s_espectral_rechaza_ruido_y_s_dominante():
    validos = {
        "s_planitud_min": 0.2,
        "p_planitud_min": 0.3,
        "p_planitud_median": 0.5,
        "p_vertical_max": 4.0,
        "p_horizontal_max": 2.0,
        "s_vertical_median": 1.0,
    }
    assert picks_signal._confirma_p_s_espectral(validos)
    assert picks_signal._confirma_p_s_espectral(
        {**validos, "s_vertical_median": 13.6, "p_horizontal_max": 4.99}
    )
    assert not picks_signal._confirma_p_s_espectral(
        {**validos, "p_planitud_min": 0.707, "p_planitud_median": 0.844}
    )
    assert not picks_signal._confirma_p_s_espectral(
        {**validos, "p_planitud_min": 0.045, "p_planitud_median": 0.203}
    )
    assert not picks_signal._confirma_p_s_espectral(
        {
            **validos,
            "p_vertical_max": 1.83,
            "p_horizontal_max": 1.12,
            "s_vertical_median": 5.04,
        }
    )
    assert picks_signal._confirma_p_s_espectral(
        {**validos, "ruido_pendiente_espectral_median": 1.4}
    )
    assert not picks_signal._confirma_p_s_espectral(
        {**validos, "ruido_pendiente_espectral_median": 1.9}
    )
    assert picks_signal._confirma_p_s_espectral(
        {
            **validos,
            "ruido_pendiente_espectral_median": 1.9,
            "p_vertical_median": 3.5,
        }
    )
    assert not picks_signal._confirma_p_s_espectral(
        {**validos, "p_planitud_median": 0.8}
    )
    assert not picks_signal._confirma_p_s_espectral(
        {
            **validos,
            "s_vertical_median": 0.2,
            "s_horizontal_max": 5.0,
            "s_planitud_median": 0.65,
            "p_vertical_max": 1.2,
            "p_horizontal_max": 2.0,
        }
    )


def test_confirma_fase_espectral_exige_ambos_componentes():
    resumen = {
        "p_vertical_median": 7.0,
        "p_horizontal_median": 6.5,
        "s_vertical_median": 8.0,
        "s_horizontal_median": 8.1,
        "s_planitud_min": 0.1,
    }
    assert picks_signal._confirma_fase_espectral(resumen, "p")
    assert picks_signal._confirma_fase_espectral(resumen, "s")
    assert not picks_signal._confirma_fase_espectral(
        {**resumen, "p_horizontal_median": 2.0}, "p"
    )
    assert not picks_signal._confirma_fase_espectral(
        {**resumen, "s_vertical_median": None}, "s"
    )
    assert not picks_signal._confirma_fase_espectral(
        {**resumen, "s_planitud_min": 0.01}, "s"
    )


def test_verificacion_espectral_rescata_s_clara(app, monkeypatch):
    monkeypatch.setattr(picks_signal, "_espectral_activa", lambda: True)

    def respuesta(payload):
        datos = _respuesta_con_s("CAND", s_sta=1.0)
        datos["resultados"][0]["espectral"] = {
            "p_snr_db": 4.0,
            "p_planitud": 0.2,
            "s_planitud": 0.6,
        }
        return datos

    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=respuesta,
    )

    assert resultado["senal_n"] == 1
    assert "C1.CAND" in resultado["detalle"]["claras"]
    assert resultado["detalle"]["solo_p"] == {}


def test_verificacion_espectral_rescata_p_clara(app, monkeypatch):
    monkeypatch.setattr(picks_signal, "_espectral_activa", lambda: True)

    def respuesta(payload):
        item = _respuesta("CAND", clasificacion="sin_senal", racha=0.0)[
            "resultados"
        ][0]
        inicio = datetime.fromisoformat(
            payload["candidates"][0]["expected_time"].replace("Z", "+00:00")
        )
        fin = datetime.fromisoformat(
            payload["candidates"][0]["expected_s_time"].replace("Z", "+00:00")
        )
        item.update(
            {
                "expected_time": payload["candidates"][0]["expected_time"],
                "expected_s_time": payload["candidates"][0]["expected_s_time"],
                "sta_lta_max": 0.1,
                "s_sta_lta_max": 8.0,
                "s_sta_lta_racha_s": 1.5,
                "s_sta_lta_time": fin.isoformat(),
                "s_p_observado_s": None,
                "s_p_esperado_s": (fin - inicio).total_seconds(),
                "espectral": {
                    "p_snr_db": 4.0,
                    "p_planitud": 0.2,
                    "s_planitud": 0.3,
                },
            }
        )
        return {"resultados": [item]}

    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=respuesta,
    )

    assert resultado["senal_n"] == 1
    assert "C1.CAND" in resultado["detalle"]["claras"]
    assert resultado["detalle"]["solo_s"] == {}


def test_verificacion_espectral_degrada_fases_no_identificables(
    app, monkeypatch
):
    monkeypatch.setattr(picks_signal, "_espectral_activa", lambda: True)

    def respuesta(payload):
        datos = _respuesta_con_s("CAND", s_sta=1.0)
        datos["resultados"][0]["espectral"] = {
            "p_snr_db": -1.0,
            "p_planitud": 0.2,
            "s_planitud": 0.2,
        }
        return datos

    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=respuesta,
    )

    assert resultado["senal_n"] == 0
    assert resultado["detalle"]["solo_p"] == {}
    assert resultado["detalle"]["solo_s"] == {}
    assert "C1.CAND" in resultado["detalle"]["dudosas"]
    assert (
        resultado["detalle"]["dudosas"]["C1.CAND"]["senal"]
        == "Dudosa: no identificable"
    )


def test_verificacion_espectral_degrada_p_s_si_falla(
    app, monkeypatch
):
    monkeypatch.setattr(picks_signal, "_espectral_activa", lambda: True)

    def respuesta(payload):
        datos = _respuesta_con_s("CAND")
        datos["resultados"][0]["espectral"] = {
            "p_snr_db": 2.0,
            "s_snr_db": 2.0,
            "p_planitud": 0.1,
            "s_planitud": 0.01,
        }
        return datos

    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=respuesta,
    )

    assert resultado["senal_n"] == 0
    assert "C1.CAND" not in resultado["detalle"]["claras"]
    assert "C1.CAND" in resultado["detalle"]["dudosas"]
    assert (
        resultado["detalle"]["dudosas"]["C1.CAND"]["senal"]
        == "Dudosa: planitud espectral insuficiente"
    )


def test_verificacion_espectral_conserva_p_s_si_confirma(
    app, monkeypatch
):
    monkeypatch.setattr(picks_signal, "_espectral_activa", lambda: True)

    def respuesta(payload):
        datos = _respuesta_con_s("CAND")
        datos["resultados"][0]["espectral"] = {
            "p_snr_db": 2.0,
            "s_snr_db": 2.0,
            "p_planitud": 0.1,
            "s_planitud": 0.1,
        }
        return datos

    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=respuesta,
    )

    assert resultado["senal_n"] == 1
    assert "C1.CAND" in resultado["detalle"]["claras"]


def test_verificacion_sp_confirma_si_p_y_s_coinciden():
    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta_con_s("CAND"),
    )

    assert resultado["senal_n"] == 1
    assert "C1.CAND" in resultado["detalle"]["claras"]
    assert resultado["detalle"]["solo_p"] == {}
    assert resultado["detalle"]["s_verificada"] is True


def test_verificacion_sp_mueve_a_solo_p_si_no_hay_s():
    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta_con_s(
            "CAND", s_sta=1.0, sp_observado=None, sp_esperado=None
        ),
    )

    assert resultado["senal_n"] == 0
    assert "C1.CAND" not in resultado["detalle"]["claras"]
    assert "C1.CAND" in resultado["detalle"]["solo_p"]
    assert resultado["detalle"]["solo_p"]["C1.CAND"]["motivo"] == (
        "Sin detección de S"
    )


def test_verificacion_sp_mueve_a_solo_p_si_el_sp_no_coincide():
    resultado = picks_signal.analizar_evento(
        _evento(),
        _detalle_candidata(),
        _tres_picks(),
        correlacionar_fn=lambda payload: _respuesta_con_s(
            "CAND", sp_observado=40.0, sp_esperado=20.0
        ),
    )

    assert resultado["senal_n"] == 0
    assert "C1.CAND" in resultado["detalle"]["solo_p"]
    assert resultado["detalle"]["solo_p"]["C1.CAND"]["motivo"] == (
        "Sin S consistente"
    )


def test_detalle_ui_incluye_solo_p_y_verificacion_sp():
    detalle = {
        "claras": {"C1.PS": ["1-10"]},
        "solo_p": {
            "C1.SOLO": {
                "bandas": ["1-10"],
                "s_bandas": [],
                "motivo": "Sin detección de S",
            }
        },
        "s_verificada": True,
        "metricas": {
            "C1.PS..HNZ": {
                "1-10": {
                    "cc_max": 0.7,
                    "lag_s": 0.2,
                    "sta_lta_max": 9.0,
                    "s_sta_lta_max": 7.0,
                    "s_p_observado_s": 20.0,
                    "s_p_esperado_s": 20.0,
                    "motivo": "P y S.",
                }
            }
        },
    }

    resumen = picks_signal.detalle_ui(detalle)

    assert resumen["s_verificada"] is True
    assert "C1.SOLO" in resumen["solo_p"]
    assert resumen["metricas"]["C1.PS"]["s_sta_lta_max"] == 7.0
    assert resumen["metricas"]["C1.PS"]["s_p_diferencia_s"] == 0.0


def test_distancias_canonicas_filtra_por_evento(tmp_path):
    workspace = _preparar_reporte(tmp_path)

    todas = picks_signal.distancias_canonicas(workspace, "seiscomp")
    filtradas = picks_signal.distancias_canonicas(
        workspace, "seiscomp", event_ids={"seiscomp:000001"}
    )

    assert "seiscomp:000001" in todas
    assert filtradas == todas
    assert (
        picks_signal.distancias_canonicas(
            workspace, "seiscomp", event_ids={"seiscomp:otro"}
        )
        == {}
    )


def test_resultados_por_evento_agrupa_resultados_vigentes(app, tmp_path):
    workspace = _preparar_reporte(tmp_path)
    fila = picks_coverage.leer(workspace, "seiscomp")[0]
    picks_signal.guardar_resultado(
        "seiscomp",
        fila,
        {
            "senal_n": 2,
            "senal_estaciones": "C1.CAND (1-5,1-10)",
            "senal_estado": "analizado",
            "detalle": {},
        },
    )

    resultados = picks_signal.resultados_por_evento(
        "seiscomp", [fila["evento"]]
    )

    assert fila["evento"] in resultados
    assert resultados[fila["evento"]][0].senal_n == 2
