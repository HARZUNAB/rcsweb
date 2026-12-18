"""Pruebas de integración de orígenes alternativos en catálogo y revisión."""

from __future__ import annotations

import csv
import json
import re
from datetime import UTC, datetime

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import Job, JobSource, nuevo_uuid
from app.services import indicios
from app.services.workspace import crear_workspace, ruta_workspace


def _job_con_origenes(
    login,
    modo_alternativa: str = "automatic",
    alias_referencia: str = "Eventquery",
    alias_fuente: str = "SeisComp",
    fases_preferida: int = 10,
    fases_alternativa: int = 14,
    con_alternativa: bool = True,
) -> Job:
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.flush()
    db.session.add(
        JobSource(
            job_id=job.id,
            kind="seiscomp",
            alias=alias_fuente,
            format="local_export",
            role="local_principal",
            status="ok",
        )
    )
    db.session.add(
        JobSource(
            job_id=job.id,
            kind="eventquery",
            alias=alias_referencia,
            format="referencia",
            role="referencia",
            status="ok",
        )
    )
    db.session.commit()
    workspace = crear_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {},
                "no_actualizados": {},
                "repetidos": {},
                "catalogos": {
                    "seiscomp": {
                        "archivo": "datos/seiscomp_parametros.csv",
                        "filas": 1,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    with (
        workspace / "datos" / "seiscomp_parametros.csv"
    ).open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(
            [
                "Fecha_Hora",
                "Latitud",
                "Longitud",
                "Prof.",
                "Mag.",
                "Tipo_mag.",
                "Analista",
                "Referencia",
                "Percep.",
            ]
        )
        escritor.writerow(
            [
                "2026-10-01 00:00:00",
                "-30.0",
                "-71.0",
                "30.0",
                "4.5",
                "MLv",
                "analista",
                "Chile",
                "No",
            ]
        )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "source_event_id": "csn_sc62026abc",
                "raw_index": 0,
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 4.5,
                "magnitude_type": "MLv",
                "analyst": "analista",
            }
        ],
    )
    origenes = [
        {
            "source_id": "seiscomp",
            "event_id": "seiscomp:000000",
            "origin_id": "Origin/preferida",
            "is_preferred": True,
            "event_time": "2026-10-01 00:00:00",
            "latitude": -30.0,
            "longitude": -71.0,
            "depth_km": 30.0,
            "used_phase_count": fases_preferida,
            "used_station_count": 8,
            "magnitude": 4.5,
            "magnitude_type": "MLv",
            "magnitude_station_count": 7,
            "evaluation_status": "confirmed",
            "evaluation_mode": "manual",
        }
    ]
    if con_alternativa:
        origenes.append(
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/alternativa",
                "is_preferred": False,
                "event_time": "2026-10-01 00:00:05",
                "latitude": -30.2,
                "longitude": -71.3,
                "depth_km": 25.5,
                "used_phase_count": fases_alternativa,
                "used_station_count": 11,
                "magnitude": 4.4,
                "magnitude_type": "MLv",
                "magnitude_station_count": 7,
                "evaluation_status": "",
                "evaluation_mode": modo_alternativa,
            }
        )
    canonical.escribir_registros(
        canonical.ruta_origenes(workspace, "seiscomp"), origenes
    )
    ruta_resumen = indicios.ruta_resumen(workspace)
    ruta_resumen.parent.mkdir(parents=True, exist_ok=True)
    ruta_resumen.write_text(
        json.dumps(
            {
                "esquema": indicios.ESQUEMA_INDICIOS,
                "fuentes": {},
                "total": {
                    "eventos_referencia": 0,
                    "residual_temporal": False,
                },
            }
        ),
        encoding="utf-8",
    )
    return job


def test_catalogo_muestra_columna_de_solucion_alternativa(
    client, login
):
    job = _job_con_origenes(login)
    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/catalogo"
    )
    html = respuesta.get_data(as_text=True)
    assert "Solución alternativa" in html
    assert "1 evento" in html


def test_revision_muestra_pestana_y_fila_de_origen_alternativo(
    client, login
):
    job = _job_con_origenes(login)
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    assert "Soluciones alternativas" in html
    assert "Solución alternativa con más datos" in html
    assert 'id="leyenda-soluciones-alternativas"' in html
    assert "no reemplaza a la preferida" in html
    assert "Colores del botón Alt. +N fases:" in html
    assert "Es distinto de la solución preferente del cruce con Eventquery" in html
    assert "Origin/alternativa" in html or "Alt. +4 fases" in html
    assert "modal-origenes-alternativos" in html
    assert "btn-marcar-origenes" in html
    assert "Marcar para revisión" in html
    assert "data-origenes=" in html
    assert "Fecha y hora" in html
    assert "Latitud" in html
    assert "Longitud" in html
    assert "Prof. (km)" in html
    assert "mapas_origenes.js" in html
    assert 'id="modal-origenes-mapas"' in html
    assert "#soluciones-evento" in html
    assert "btn-origen-alternativo" in html
    assert "btn-warning" in html
    assert "btn-danger" not in html
    assert "Sin alternativas" not in html
    assert "Sin datos de orígenes" not in html


def test_revision_muestra_comparar_soluciones_si_preferida_gana(
    client, login
):
    job = _job_con_origenes(
        login, fases_preferida=14, fases_alternativa=10
    )
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "revision_picks_seiscomp.csv").write_text(
        "evento,sin_picar_n,no_usadas_n\nseiscomp:000000,2,0\n",
        encoding="utf-8",
    )
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)
    assert "Comparar soluciones" in html
    assert "btn-outline-secondary js-origenes-alternativos" in html
    assert "Alt. +4 fases" not in html
    assert "Sin alternativas" not in html
    assert "Sin datos de orígenes" not in html

    solo_mejores = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    assert "Comparar soluciones" not in solo_mejores


def test_revision_muestra_sin_alternativas_si_solo_hay_preferida(
    client, login
):
    job = _job_con_origenes(login, con_alternativa=False)
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "revision_picks_seiscomp.csv").write_text(
        "evento,sin_picar_n,no_usadas_n\nseiscomp:000000,2,0\n",
        encoding="utf-8",
    )
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)
    assert "Sin alternativas" in html
    assert "El evento solo tiene la solución preferida" in html
    assert "js-origenes-alternativos" not in html
    assert "Sin datos de orígenes" not in html


def test_revision_muestra_sin_datos_de_origenes(client, login):
    job = _job_con_origenes(login)
    workspace = ruta_workspace(job.id)
    canonical.ruta_origenes(workspace, "seiscomp").unlink()
    (workspace / "resultados" / "revision_picks_seiscomp.csv").write_text(
        "evento,sin_picar_n,no_usadas_n\nseiscomp:000000,2,0\n",
        encoding="utf-8",
    )
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)
    assert "Sin datos de orígenes" in html
    assert "No hay orígenes extraídos para este evento o fuente" in html
    assert "Sin alternativas" not in html
    assert "js-origenes-alternativos" not in html


def test_revision_marca_en_rojo_una_alternativa_manual(client, login):
    job = _job_con_origenes(login, modo_alternativa="manual")
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    assert "btn-origen-alternativo" in html
    assert "btn-danger" in html
    assert "La alternativa con más fases es manual" in html


def test_revision_marca_como_mixta_si_extras_son_automaticas(
    client, login
):
    job = _job_con_origenes(login, modo_alternativa="manual")
    workspace = ruta_workspace(job.id)
    filas = []
    for indice in range(10):
        filas.append(
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/preferida",
                "network": "C1",
                "station": f"P{indice:02d}",
                "location": "",
                "channel": "HHZ",
                "phase": "P",
                "pick_status": "manual",
            }
        )
    for indice in range(14):
        filas.append(
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/alternativa",
                "network": "C1",
                "station": f"P{indice:02d}",
                "location": "",
                "channel": "HHZ",
                "phase": "P",
                "pick_status": (
                    "automatic" if indice >= 10 else "manual"
                ),
            }
        )
    canonical.escribir_registros(
        canonical.ruta_origenes_fases(workspace, "seiscomp"),
        filas,
    )

    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    assert "btn-origen-alternativo" in html
    assert "btn-info text-dark" in html
    assert "btn-danger" not in html
    assert "manual con extras automáticas" in html
    assert (
        "La solución alternativa es manual, pero las fases adicionales "
        "son automáticas" in html
    )


def test_revision_y_detalle_usan_alias_dinamicos(client, login):
    job = _job_con_origenes(
        login,
        alias_referencia="Referencia CSN",
        alias_fuente="Soluciones CSN",
    )
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    html_plano = " ".join(html.split())
    assert "Cruce estimado contra Referencia CSN" in html_plano
    assert "Cruce estimado contra Eventquery" not in html_plano
    assert "reportada por Soluciones CSN" in html_plano

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    ).get_data(as_text=True)
    detalle_plano = " ".join(detalle.split())
    assert "Cruce con Referencia CSN" in detalle_plano
    assert "reportada por Soluciones CSN" in detalle_plano


def test_origen_alternativo_hereda_cruce_y_solucion(
    client, login, monkeypatch
):
    monkeypatch.setattr(
        "app.blueprints.results.indicios.estado_cruce_eventquery",
        lambda *args, **kwargs: True,
    )
    monkeypatch.setattr(
        "app.blueprints.results._panel_catalogo",
        lambda *args, **kwargs: {
            "eventos": [
                {
                    "origen": {
                        "tabla": "catalogos",
                        "opcion": "seiscomp",
                        "fila": 0,
                    },
                    "sospechoso": True,
                    "residuo_km": 1.0,
                    "perp_km": 2.0,
                    "along_km": 10.0,
                    "perfil": "P001",
                }
            ]
        },
    )
    job = _job_con_origenes(login)
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    assert "Con cruce" in html
    assert "Sospechosa" in html


def test_solucion_alternativa_mixta_muestra_cruce_y_solucion(
    client, login, monkeypatch
):
    monkeypatch.setattr(
        "app.blueprints.results.indicios.estado_cruce_eventquery",
        lambda *args, **kwargs: True,
    )
    monkeypatch.setattr(
        "app.blueprints.results._panel_catalogo",
        lambda *args, **kwargs: {
            "eventos": [
                {
                    "origen": {
                        "tabla": "catalogos",
                        "opcion": "seiscomp",
                        "fila": 0,
                    },
                    "sospechoso": True,
                    "residuo_km": 1.0,
                    "perp_km": 2.0,
                    "along_km": 10.0,
                    "perfil": "P001",
                }
            ]
        },
    )
    job = _job_con_origenes(login)
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "revision_picks_seiscomp.csv").write_text(
        "evento,sin_picar_n,no_usadas_n\nseiscomp:000000,2,0\n",
        encoding="utf-8",
    )
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    assert "No evaluado (solo picks)" not in html
    assert "No evaluada" not in html
    assert "Con cruce" in html
    assert "Sospechosa" in html


def test_atributo_de_origenes_es_json_valido(client, login):
    job = _job_con_origenes(login)
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    ).get_data(as_text=True)
    coincidencia = re.search(r"data-origenes='([^']*)'", html)
    assert coincidencia is not None
    datos = json.loads(coincidencia.group(1))
    assert datos["preferida"]["origin_id"] == "Origin/preferida"
    assert datos["preferida"]["latitude"] == -30.0
    assert datos["preferida"]["longitude"] == -71.0
    assert datos["preferida"]["depth_km"] == 30.0
    assert datos["mejor_alternativa"]["origin_id"] == "Origin/alternativa"
    assert datos["mejor_alternativa"]["event_time"] == "2026-10-01 00:00:05"
    assert datos["mejor_alternativa"]["latitude"] == -30.2
    assert datos["mejor_alternativa"]["longitude"] == -71.3
    assert datos["mejor_alternativa"]["depth_km"] == 25.5
    assert datos["alternativas"][0]["origin_id"] == "Origin/alternativa"


def test_detalle_muestra_soluciones_del_evento(client, login):
    job = _job_con_origenes(login)
    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert "Soluciones del evento" in html
    assert "¿Cómo se define la solución alternativa?" in html
    assert "¿Cómo se define una solución con más datos?" not in html
    assert "elegido por más fases usadas" in html
    assert "Se avisa en amarillo" in html
    assert "Origin/alternativa" in html
    assert "2026-10-01 00:00:05" in html
    assert "-30.200" in html
    assert "-71.300" in html
    assert "25.5" in html
    assert "Comparación visual en planta y perfil" in html
    assert "soluciones-mapas-datos" in html
    assert "mapas_origenes.js" in html
    fila_preferida = _fila_detalle_origen(html, "Origin/preferida")
    fila_alternativa = _fila_detalle_origen(html, "Origin/alternativa")
    assert "fila-preferida" in fila_preferida
    assert "table-primary" not in fila_preferida
    assert "marcador" not in fila_preferida
    assert "fila-alternativa-referencia" in fila_alternativa
    assert "fila-alternativa-mejor" in fila_alternativa
    assert "table-warning" not in fila_alternativa
    assert "marcador" not in fila_alternativa


def test_detalle_resalta_alternativa_sin_mejora_en_fases(client, login):
    job = _job_con_origenes(
        login, fases_preferida=14, fases_alternativa=10
    )
    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert "Sin alternativa con más fases" in html
    assert "La solución preferida usa" not in html
    fila_preferida = _fila_detalle_origen(html, "Origin/preferida")
    assert "fila-preferida" in fila_preferida
    assert "table-primary" not in fila_preferida
    assert "marcador" not in fila_preferida
    assert "fila-alternativa-referencia" not in fila_preferida
    fila_alternativa = _fila_detalle_origen(html, "Origin/alternativa")
    assert "fila-alternativa-referencia" in fila_alternativa
    assert "fila-alternativa-mejor" not in fila_alternativa
    assert "table-warning" not in fila_alternativa
    assert "marcador" not in fila_alternativa
    datos = _datos_mapas_origenes(html)
    assert datos["tiene_alternativa_mejor"] is False
    assert datos["delta_fases"] == -4
    assert datos["preferida"]["origin_id"] == "Origin/preferida"
    assert datos["mejor_alternativa"]["origin_id"] == "Origin/alternativa"
    assert (
        "El detalle de fases P/S por estación no está disponible para este trabajo."
        in html
    )


def test_detalle_sin_fases_del_evento_no_muestra_ceros(client, login):
    job = _job_con_origenes(
        login, fases_preferida=14, fases_alternativa=10
    )
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_origenes_fases(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:999999",
                "origin_id": "Origin/otro",
                "network": "C1",
                "station": "MG04",
                "location": "00",
                "channel": "HHZ",
                "phase": "P",
                "pick_status": "manual",
            }
        ],
    )
    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert "Sin fases P/S registradas para este evento." in html
    assert "Fases usadas P/S por estación" not in html
    assert "Total: <strong>0</strong>" not in html
    assert "Comparación visual en planta y perfil" in html
    assert "soluciones-mapas-datos" in html
    datos = _datos_mapas_origenes(html)
    assert datos["disponible"] is True
    assert datos["tiene_fases"] is False
    assert datos["tabla_mejor"] == []

    endpoint = client.get(
        f"/jobs/{job.id}/indicios/origenes/seiscomp:000000/fases",
        query_string={"fuente": "seiscomp"},
    )
    assert endpoint.status_code == 200
    detalle = endpoint.get_json()
    assert detalle["disponible"] is True
    assert detalle["tiene_fases"] is False
    assert detalle["tabla_mejor"] == []


def _fila_detalle_origen(html: str, origin_id: str) -> str:
    coincidencia = re.search(
        r'<tr[^>]*data-origen-id="'
        + re.escape(origin_id)
        + r'"[^>]*>.*?</tr>',
        html,
        re.S,
    )
    assert coincidencia is not None
    return coincidencia.group(0)


def _datos_mapas_origenes(html: str) -> dict:
    coincidencia = re.search(
        r'<script type="application/json" id="soluciones-mapas-datos">'
        r"(.*?)</script>",
        html,
        re.S,
    )
    assert coincidencia is not None
    return json.loads(coincidencia.group(1))


def test_catalogo_csv_incluye_la_columna_de_origen(client, login):
    job = _job_con_origenes(login)
    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/catalogo.csv"
    )
    assert respuesta.status_code == 200
    texto = respuesta.get_data(as_text=True)
    assert "Solución alternativa" in texto
    assert "Sí (+4 fases)" in texto


def _agregar_fases_origenes(workspace):
    canonical.escribir_registros(
        canonical.ruta_origenes_fases(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/preferida",
                "network": "C1",
                "station": "MG04",
                "location": "00",
                "channel": "HHZ",
                "phase": "P",
                "pick_status": "manual",
            },
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/preferida",
                "network": "C1",
                "station": "MG04",
                "location": "00",
                "channel": "HHN",
                "phase": "S",
                "pick_status": "automatic",
            },
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/alternativa",
                "network": "C1",
                "station": "MG04",
                "location": "00",
                "channel": "HHZ",
                "phase": "P",
                "pick_status": "manual",
            },
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/alternativa",
                "network": "C1",
                "station": "MG04",
                "location": "00",
                "channel": "HHN",
                "phase": "S",
                "pick_status": "manual",
            },
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000000",
                "origin_id": "Origin/alternativa",
                "network": "C1",
                "station": "MG02",
                "location": "00",
                "channel": "HHZ",
                "phase": "P",
                "pick_status": "automatic",
            },
        ],
    )


def test_endpoint_fases_origen_alternativo(client, login):
    job = _job_con_origenes(login)
    workspace = ruta_workspace(job.id)
    _agregar_fases_origenes(workspace)

    respuesta = client.get(
        f"/jobs/{job.id}/indicios/origenes/seiscomp:000000/fases",
        query_string={"fuente": "seiscomp"},
    )
    assert respuesta.status_code == 200
    datos = respuesta.get_json()
    assert datos["disponible"] is True
    assert datos["tiene_fases"] is True
    assert datos["preferida"]["resumen_fases"]["manuales"] == 1
    assert datos["preferida"]["resumen_fases"]["automaticas"] == 1
    assert datos["mejor_alternativa"]["resumen_fases"]["manuales"] == 2
    assert datos["mejor_alternativa"]["resumen_fases"]["automaticas"] == 1
    assert datos["mejor_alternativa"]["resumen_fases"]["por_fase"]["S"]["manuales"] == 1
    tabla = {
        fila["estacion"]: fila for fila in datos["tabla_mejor"]
    }
    assert tabla["C1.MG04.00"]["preferida"]["P"] == ["manual"]
    assert tabla["C1.MG04.00"]["alternativa"]["S"] == ["manual"]
    assert tabla["C1.MG02.00"]["alternativa"]["P"] == ["automatic"]


def test_endpoint_fases_origen_incluye_mapa_perfil(
    client, login, monkeypatch
):
    job = _job_con_origenes(login)
    workspace = ruta_workspace(job.id)
    _agregar_fases_origenes(workspace)
    monkeypatch.setattr(
        "app.services.plots.perfil_para_evento",
        lambda *args, **kwargs: {"id": "P001"},
    )
    monkeypatch.setattr(
        "app.services.plots.proyectar_en_perfil",
        lambda lon, lat, perfil: (2.5, 40.0),
    )
    monkeypatch.setattr(
        "app.services.panels.perfiles_grafico",
        lambda ids: {
            ids[0]: {
                "topo_p": [0, 40],
                "topo_alt": [0, 1000],
                "slab_p": [0, 40],
                "slab_depth": [10, 30],
            }
        },
    )

    respuesta = client.get(
        f"/jobs/{job.id}/indicios/origenes/seiscomp:000000/fases",
        query_string={"fuente": "seiscomp"},
    )
    assert respuesta.status_code == 200
    datos = respuesta.get_json()
    assert datos["perfil_mapa"]["id"] == "P001"
    assert datos["preferida"]["along_km"] == 40.0
    assert datos["preferida"]["perp_km"] == 2.5
    assert datos["mejor_alternativa"]["along_km"] == 40.0


def test_endpoint_fases_origen_invalido(client, login):
    job = _job_con_origenes(login)
    respuesta = client.get(
        f"/jobs/{job.id}/indicios/origenes/seiscomp:999999/fases",
        query_string={"fuente": "seiscomp"},
    )
    assert respuesta.status_code == 404


def test_revision_filtra_soluciones_alternativas_por_estado_de_cruce(
    client, login, monkeypatch
):
    monkeypatch.setattr(
        "app.blueprints.results.indicios.estado_cruce_eventquery",
        lambda *args, **kwargs: True,
    )
    job = _job_con_origenes(login)
    base = f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=origenes"
    con = client.get(base + "&cruce=con_cruce").get_data(as_text=True)
    sin = client.get(base + "&cruce=sin_cruce").get_data(as_text=True)
    assert "Alt. +4 fases" in con
    assert "Alt. +4 fases" not in sin
    assert "Con cruce preferente (1)" in con


def test_detalle_muestra_fases_p_s_por_estacion(client, login):
    job = _job_con_origenes(login)
    _agregar_fases_origenes(ruta_workspace(job.id))
    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    ).get_data(as_text=True)
    assert "Fases usadas P/S por estación" in html
    assert "C1.MG04.00" in html
    assert "Manual" in html
    assert "Automático" in html
