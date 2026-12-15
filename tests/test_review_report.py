"""Pruebas del informe compacto de solicitudes de revisión."""

from __future__ import annotations

from docx import Document

from app.services import review_report


def _evento() -> dict:
    return {
        "fila": {
            "evento": "seiscomp:000584",
            "id_evento_fuente": "csn_prueba",
            "fecha_hora": "2026-11-06 07:23:35",
            "latitud": -28.359,
            "longitud": -71.875,
            "profundidad_km": 46.5,
            "magnitud": 3.6,
            "magnitud_tipo": "MLv",
            "analista": "maca",
            "cruce_eventquery": "con_cruce",
            "sospechoso": "Sí",
            "prioridad": "Alta",
            "motivo_prioridad": "Localización",
            "contexto": "débil",
            "n_usadas": 14,
            "max_residual_usado": 1.0,
        },
        "canonico": {},
        "clasificacion": {"residuo_km": 33.1, "perfil": "perfil-prueba"},
        "url": "http://localhost:8000/jobs/job/resultados/catalogos/seiscomp/584",
    }


def test_resumen_compacto():
    datos = dict(review_report._resumen(_evento()))

    assert datos["Solución"] == "Sospechosa"
    assert "Prioridad" not in datos
    assert "Motivo de prioridad" not in datos
    assert "residuo" not in datos["Solución"]
    for clave in (
        "Perfil",
        "Motivo",
        "Cobertura",
        "Estaciones usadas",
        "Máximo residual",
        "Enlace",
    ):
        assert clave not in datos


def test_resumen_traduce_solucion():
    evento = _evento()
    evento["fila"]["sospechoso"] = "No"
    evento["fila"]["motivo_prioridad"] = ""
    evento["fila"]["motivo"] = "fase"
    datos = dict(review_report._resumen(evento))
    assert datos["Solución"] == "Normal"
    assert "Motivo de prioridad" not in datos

    evento["fila"]["sospechoso"] = "Desconocido"
    datos = dict(review_report._resumen(evento))
    assert datos["Solución"] == "Sin evaluar"


def test_resumen_incluye_solucion_alternativa():
    evento = _evento()
    evento["fila"]["origen_alternativo"] = {
        "tiene_alternativa_mejor": True,
        "delta_fases": 4,
        "delta_estaciones": 3,
        "preferida": {
            "origin_id": "Origin/preferida",
            "event_time": "2026-10-01 00:00:00",
            "latitude": -30.0,
            "longitude": -71.0,
            "depth_km": 30.0,
            "used_phase_count": 10,
            "used_station_count": 8,
        },
        "mejor_alternativa": {
            "origin_id": "Origin/alternativa",
            "event_time": "2026-10-01 00:00:05",
            "latitude": -30.2,
            "longitude": -71.3,
            "depth_km": 25.5,
            "used_phase_count": 14,
            "used_station_count": 11,
            "magnitude": 4.4,
            "magnitude_type": "MLv",
            "magnitude_station_count": 7,
        },
    }
    datos = dict(review_report._resumen(evento))
    assert datos["Motivo"] == "Solución disponible con más datos"
    assert "Origin/alternativa" in datos["Solución alternativa"]
    assert "2026-10-01 00:00:05" in datos["Solución alternativa"]
    assert "-30.200, -71.300" in datos["Solución alternativa"]
    assert "25.5 km" in datos["Solución alternativa"]
    assert "2026-10-01 00:00:00" in datos["Solución preferida"]
    assert datos["Diferencia"] == "+4 fases · +3 estaciones"


def test_docx_no_imprime_evidencia_ni_enlace(tmp_path):
    datos = {
        "job_id": "job-prueba",
        "source": "seiscomp",
        "creado_por": "admin",
        "asignado": "maca",
        "elaborado": "2026-11-18 10:00",
        "eventos": [_evento()],
        "nota": "",
    }
    ruta = tmp_path / "informe.docx"
    review_report.generar_docx(datos, ruta)

    documento = Document(ruta)
    textos = [parrafo.text for parrafo in documento.paragraphs]
    for tabla in documento.tables:
        for fila in tabla.rows:
            for celda in fila.cells:
                textos.append(celda.text)
    unido = "\n".join(textos)

    assert "Solución" in unido
    assert "Sospechosa" in unido
    assert "Prioridad" not in unido
    assert "Motivo de prioridad" not in unido
    assert "Evidencia de fases" not in unido
    assert "Sin inconsistencia de fases." not in unido
    assert "residuo" not in unido
    assert "http://localhost" not in unido


def test_resumen_incluye_linea_wadati():
    evento = _evento()
    evento["fila"].update(
        {
            "wadati_n": 5,
            "wadati_vp_vs": "1.68",
            "wadati_r2": "0.00",
            "wadati_dispersion": "13.82",
            "wadati_calidad": "dudoso",
        }
    )

    datos = dict(review_report._resumen(evento))

    assert datos["Wadati"] == (
        "N 5 · Vp/Vs 1.68 · R² 0.00 · dispersión 13.82 s · Dudoso"
    )


def test_resumen_omite_wadati_insuficiente():
    evento = _evento()
    evento["fila"]["wadati_n"] = 2

    datos = dict(review_report._resumen(evento))

    assert "Wadati" not in datos


def test_resumen_incluye_formas_de_onda():
    evento = _evento()
    evento["fila"]["ondas"] = {
        "consultadas": 34,
        "disponibles": 28,
        "sin_datos": 6,
        "consultado_en": "2026-11-19T14:59:05+00:00",
    }

    datos = dict(review_report._resumen(evento))

    assert datos["Formas de onda"] == (
        "28 disponibles sin usar · 34 consultadas · 6 sin datos"
        " · consulta 2026-11-19 14:59"
    )


def test_resumen_omite_formas_de_onda_sin_consulta():
    datos = dict(review_report._resumen(_evento()))

    assert "Formas de onda" not in datos


def test_resumen_publicacion_con_candidato():
    evento = _evento()
    evento["fila"].update(
        {
            "kind": "publicacion",
            "cruce": {
                "candidato": {
                    "evento_local": "seiscomp:000280",
                    "fecha_local": "2026-11-03 11:51:19",
                    "etiqueta": "SeisComp",
                    "dt_seg": 4.0,
                    "dist_km": 12.4,
                },
                "diferencias": {"profundidad": 40.9, "magnitud": -0.1},
                "criterio": {
                    "texto": "Fuera del cruce estricto (Δt 4.0 s > 3 s)."
                },
            },
        }
    )

    datos = dict(review_report._resumen(evento))

    assert datos["Tipo de solicitud"] == "Publicación"
    assert "seiscomp:000280" in datos["Solución local (antecedente)"]
    assert "Δprof +40.9 km" in datos["Comparación"]
    assert datos["Criterio de cruce"].startswith("Fuera del cruce estricto")
    assert "actualizarla" in datos["Acción solicitada"]


def test_resumen_solucion_local_con_referencia_eventquery():
    evento = _evento()
    evento["fila"].update(
        {
            "kind": "solucion",
            "cruce_eventquery": "con_cruce",
            "cruce": {
                "candidato": {
                    "fuente": "eventquery",
                    "evento_local": "eventquery:001013",
                    "fecha_local": "2026-11-26 07:26:24",
                    "etiqueta": "Eventquery",
                    "dt_seg": 0.0,
                    "dist_km": 0.1,
                },
                "diferencias": {"profundidad": 0.0, "magnitud": 0.0},
                "criterio": {
                    "texto": "Cruce según la atribución de Eventquery."
                },
            },
        }
    )

    datos = dict(review_report._resumen(evento))

    assert datos["Cruce / publicación"] == "Con cruce"
    assert "eventquery:001013" in datos["Referencia Eventquery (antecedente)"]
    assert "Δt 0.0 s" in datos["Comparación"]
    assert datos["Criterio de cruce"].startswith("Cruce según la atribución")


def test_resumen_publicacion_sin_candidato():
    evento = _evento()
    evento["fila"].update({"kind": "publicacion", "cruce": {"candidato": None}})

    datos = dict(review_report._resumen(evento))

    assert datos["Antecedente"] == "Sin contraparte local comparable."
    assert "sin contraparte" in datos["Acción solicitada"]
