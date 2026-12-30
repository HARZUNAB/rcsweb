"""Pruebas de las rutas de indicios y de la solicitud de revisión."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from docx import Document

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import (
    Job,
    JobSource,
    ReviewRequest,
    ReviewRequestEvent,
    ReviewRequestHistory,
    ReviewRequestNotification,
    ReviewRequestNotificationRecipient,
    User,
    nuevo_uuid,
    utcnow,
)
from app.services import (
    availability,
    indicios,
    minas,
    review_drafts,
    review_report,
    review_reports,
)
from app.services.workspace import crear_workspace, ruta_workspace


def _evento(
    analyst: str,
    *,
    event_id: str,
    source_event_id: str,
    raw_index: int = 2650,
) -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": event_id,
        "source_event_id": source_event_id,
        "event_time": "2026-10-28 15:23:36",
        "latitude": -52.857,
        "longitude": -71.570,
        "depth_km": 10.0,
        "magnitude": 3.0,
        "analyst": analyst,
        "raw_index": raw_index,
        "raw": {},
    }


def _arribo(event_id: str, estacion: str, lat: float, lon: float, pick: str, residual: float) -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": event_id,
        "network": "C1",
        "station": estacion,
        "phase": "P",
        "pick_time": pick,
        "residual": residual,
        "weight": 1.0,
        "is_used_in_solution": True,
        "azimuth": 180.0,
        "station_latitude": lat,
        "station_longitude": lon,
        "raw": {},
    }


def _preparar(app, admin: User):
    job = Job(
        id=nuevo_uuid(),
        status="done",
        period_start=None,
        period_end=None,
        created_by_id=admin.id,
    )
    db.session.add(job)
    db.session.add(
        JobSource(
            job_id=job.id,
            kind="seiscomp",
            alias="SeisComp",
            format="local_export",
            role="local_principal",
            priority=0,
            capabilities=["eventos", "arribos", "inventario"],
        )
    )
    db.session.commit()
    workspace = crear_workspace(job.id)
    eventos = [
        _evento(
            "mdur",
            event_id="seiscomp:000001",
            source_event_id="csn_sc62026vdkls",
            raw_index=0,
        ),
        _evento(
            "otro",
            event_id="seiscomp:000002",
            source_event_id="csn_otro",
            raw_index=1,
        ),
    ]
    arribos = [
        _arribo("seiscomp:000001", "MG04", -52.857232, -71.569992, "2026-10-28 15:27:41.921878", 244.2),
        _arribo("seiscomp:000001", "MG03", -51.67, -71.57, "2026-10-28 15:27:41.512964", 223.47),
        _arribo("seiscomp:000001", "MG02", -51.43, -71.57, "2026-10-28 15:27:44.457146", 222.98),
        _arribo("seiscomp:000001", "USHA", -50.15, -71.57, "2026-10-28 15:27:43.230404", 203.63),
        _arribo("seiscomp:000001", "AY05", -45.0, -71.57, "2026-10-28 15:27:42.576141", 132.89),
        _arribo("seiscomp:000002", "OTRA", 0.5, 0.0, "2026-10-28 15:23:41", 200.0),
    ]
    canonical.escribir_registros(canonical.ruta_canonica(workspace, "seiscomp"), eventos)
    canonical.escribir_registros(canonical.ruta_arribos(workspace, "seiscomp"), arribos)
    indicios.generar_indicios(workspace, ["seiscomp"], job_id=job.id)
    (workspace / "datos").mkdir(exist_ok=True)
    (workspace / "datos" / "seiscomp_parametros.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,M,mdur\n"
        "1,2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,M,otro\n",
        encoding="utf-8",
    )
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "seiscomp": {
                        "archivo": "datos/seiscomp_parametros.csv",
                        "filas": 2,
                        "columnas": [
                            "",
                            "Fecha_Hora",
                            "Latitud",
                            "Longitud",
                            "Prof.",
                            "Mag.",
                            "Tipo_mag.",
                            "Analista",
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return job


def _configurar_mina(app, tmp_path, nombre="Mina Test", lat=-52.85, lon=-71.57):
    ruta = tmp_path / "minas.csv"
    ruta.write_text(
        "nombre,lat,lon,pais,region,comuna,tipo,estado,empresa,recurso,"
        "fuente,id_origen,nombre_fuente,dist_frontera_km\n"
        f"{nombre},{lat},{lon},Chile,Los Lagos,,Subterránea,Activa,,"
        f"Oro,SERNAGEOMIN 2020,1,{nombre.upper()},\n",
        encoding="utf-8",
    )
    app.config["RCS_MINAS_CSV"] = str(ruta)
    minas.limpiar_cache()


def test_listado_marca_wadati_invalido(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    ruta = (
        ruta_workspace(job.id)
        / "resultados"
        / "indicios"
        / "indicios_seiscomp.csv"
    )
    with ruta.open(encoding="utf-8", newline="") as archivo:
        lector = csv.DictReader(archivo)
        campos = lector.fieldnames or []
        filas = list(lector)
    for fila in filas:
        if fila.get("evento") == "seiscomp:000001":
            fila.update(
                {
                    "wadati_n": "7",
                    "wadati_vp_vs": "0.66",
                    "wadati_r2": "0.00",
                    "wadati_dispersion": "0.55",
                    "wadati_calidad": "dudoso",
                }
            )
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=campos)
        escritor.writeheader()
        escritor.writerows(filas)

    login()
    html = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "todos"},
    ).get_data(as_text=True)

    assert re.search(
        r'<span class="badge text-bg-danger"\s+title="Wadati: N 7',
        html,
    )
    assert "Vp/Vs inválido" in html


def test_popover_senal_fija_estacion_y_estado():
    js = (
        Path(__file__).parents[1]
        / "app"
        / "static"
        / "js"
        / "senal_picks.js"
    ).read_text(encoding="utf-8")
    assert "rcs-senal-tabla-fija" in js
    assert js.index("<th>Estación</th>") < js.index("<th>Estado</th>")
    assert js.index("<th>Estado</th>") < js.index("<th class='text-end'>Dist.</th>")
    assert "<th>Ruido</th>" in js
    assert "origenes_detalle" in js
    assert "textoRuido" in js


def test_lista_y_detalle_de_indicios(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    login()

    listado = client.get(f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos")
    assert listado.status_code == 200
    html = listado.get_data(as_text=True)
    assert "Revisión de eventos" in html
    assert "Inconsistencias de fase" in html
    assert "Sin señal de fase" not in html
    assert "Cobertura" in html
    assert "Wadati" in html
    assert "Calidad Wadati" in html
    assert "no cambia la prioridad" in html
    assert "csn_sc62026vdkls" in html
    assert "Revisión prioritaria" in html
    assert "Prioridad" in html
    assert "sort=fecha" in html
    assert "Urgencia → cobertura → estaciones sin aportar" in html
    assert "Las soluciones de un mismo evento publicado quedan juntas" in html
    assert "Mostrando 1–2 de 2" in html
    assert "tabla-revision-fija" in html
    assert "con-seleccion" in html
    assert "Mapa</a>" not in html
    assert "/resultados/catalogos/seiscomp/0" in html
    assert "#indicios-fases" in html
    assert "Puntual" in html
    assert "Estaciones" in html
    assert "mdur" in html
    assert "· sin usuario" in html
    assert "Cruce / publicación" in html
    assert "Inconsist. fase" in html
    assert "Estaciones disp." in html
    assert 'class="col-fecha"' in html
    assert 'class="table-responsive tabla-listado-scroll"' in html
    assert "¿Qué significan estos términos?" in html
    assert "Mostrar miniaturas de perfil y planta" in html
    assert "evento-revision-celda" in html
    assert "btn-miniaturas-icono" in html
    assert 'aria-label="Ver miniaturas"' in html
    assert ">Ver miniaturas<" not in html
    assert "Ver bandeja" in html
    assert "volver_etiqueta=Volver" in html
    assert 'id="bandeja-modal"' in html
    assert "data-bandeja-modal" in html
    assert "bandeja_modal.js" in html
    assert "senal_progreso.js" in html
    assert "senal_picks.js" in html
    assert "revision_seleccion.js" in html
    enlace_bandeja = re.search(
        r'href="([^"]*paneles/bandeja[^"]*)"', html
    )
    assert enlace_bandeja
    bandeja = client.get(
        enlace_bandeja.group(1).replace("&amp;", "&")
    ).get_data(as_text=True)
    assert "Volver a revisión" in bandeja
    assert "miniatura.png" in html
    assert 'id="mapa-chile-mini"' in html
    assert "inversion" not in html.lower()

    ajeno = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos&analista=fuente:mdur"
    )
    assert ajeno.status_code == 200
    html_ajeno = ajeno.get_data(as_text=True)
    assert "csn_sc62026vdkls" in html_ajeno
    assert "csn_otro" not in html_ajeno
    assert 'value="fuente:mdur"' in html_ajeno

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )
    assert detalle.status_code == 200
    html = detalle.get_data(as_text=True)
    assert "Revisión del evento" in html
    assert "Cobertura" in html
    assert "Evidencia" in html
    assert "244.2" in html
    assert "¿Qué significan estos términos?" in html
    assert "Solicitar revisión" in html
    assert (
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0/revisar" in html
    )
    assert "Pedir revisión" not in html
    assert "data-sortable" in html
    assert "tabla_orden.js" in html
    assert "Fase inconsistente con la distancia" in html
    assert "inversion" not in html.lower()

    antigua = client.get(
        f"/jobs/{job.id}/indicios/seiscomp/seiscomp:000001"
    )
    assert antigua.status_code == 404


def test_listado_revision_pagina_y_ordena_en_servidor(app, client, login, monkeypatch):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    monkeypatch.setitem(app.config, "RCS_REVISION_POR_PAGINA", 1)
    login()

    primera = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "todos"},
    ).get_data(as_text=True)
    assert "Mostrando 1–1 de 2" in primera
    assert "pagina=2" in primera
    assert "Siguiente" in primera
    assert "1 / 2" in primera

    segunda = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={
            "fuente": "seiscomp",
            "alcance": "todos",
            "pagina": "2",
            "sort": "fecha",
            "dir": "desc",
        },
    ).get_data(as_text=True)
    assert "Mostrando 2–2 de 2" in segunda
    assert 'aria-sort="descending"' in segunda
    assert "▼" in segunda
    assert "Anterior" in segunda
    assert "sort=fecha" in segunda

    ordenada = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={
            "fuente": "seiscomp",
            "alcance": "todos",
            "sort": "evento",
            "dir": "asc",
        },
    ).get_data(as_text=True)
    assert "sort=evento" in ordenada
    assert "dir=desc" in ordenada


def test_detalle_con_cruce_muestra_web_del_dia_eventquery(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    workspace = ruta_workspace(job.id)
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "fecha_local,lat_local,lon_local,fecha_eventquery,n_fila_eventquery\n"
        "2026-10-28 15:23:36,-52.857,-71.570,2026-10-29 00:01:00,10\n",
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0",
        query_string={
            "volver": f"/jobs/{job.id}/indicios?fuente=seiscomp"
        },
    ).get_data(as_text=True)

    assert "Web 2026-10-29" in html
    assert (
        "https://www.sismologia.cl/sismicidad/catalogo/2026/10/20261029.html"
        in html
    )
    assert 'target="_blank"' in html


def test_alcance_publicados_redirige_a_cruce_eventquery(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "publicados"},
    )
    assert respuesta.status_code == 302
    assert "alcance=cruce_eventquery" in respuesta.headers["Location"]

    final = client.get(respuesta.headers["Location"])
    assert final.status_code == 200
    html = final.get_data(as_text=True)
    assert "Con cruce" in html


def test_miniatura_de_evento_de_revision(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0/miniatura.png"
    )
    assert respuesta.status_code == 200
    assert respuesta.content_type == "image/png"
    assert respuesta.data.startswith(b"\x89PNG")


def test_filas_sospechosas_sin_fase(monkeypatch, tmp_path):
    from app.blueprints import results as results_bp

    datos = {
        "eventos": [
            {
                "sospechoso": True,
                "origen": {
                    "tabla": "catalogos",
                    "opcion": "seiscomp",
                    "fila": 900,
                },
            },
            {
                "sospechoso": False,
                "origen": {
                    "tabla": "catalogos",
                    "opcion": "seiscomp",
                    "fila": 901,
                },
            },
            {
                "sospechoso": True,
                "origen": {
                    "tabla": "catalogos",
                    "opcion": "seiscomp",
                    "fila": 902,
                },
            },
        ]
    }

    def _evento(fila, event_id):
        return {
            "event_id": event_id,
            "source_event_id": f"e{fila}",
            "event_time": "2026-10-29 10:00:00",
            "latitude": -30.0,
            "longitude": -71.0,
            "depth_km": 30.0,
            "magnitude": 4.0,
            "analyst": "mdur",
            "raw_index": fila,
            "raw": {},
        }

    monkeypatch.setattr(results_bp.panels, "cargar", lambda *a, **k: datos)
    monkeypatch.setattr(
        results_bp.canonical,
        "leer_canonico",
        lambda *a, **k: [
            _evento(900, "seiscomp:000900"),
            _evento(901, "seiscomp:000901"),
            _evento(902, "seiscomp:000902"),
        ],
    )
    monkeypatch.setattr(
        results_bp.indicios, "indice_cruces_eventquery", lambda *a, **k: {}
    )
    monkeypatch.setattr(
        results_bp.indicios,
        "estado_cruce_eventquery",
        lambda ws, fuente, evento, indice=None: evento["raw_index"] != 902,
    )
    monkeypatch.setattr(
        results_bp.canonical,
        "leer_arribos_eventos",
        lambda *a, **k: [
            {
                "event_id": "seiscomp:000900",
                "network": "C1",
                "station": estacion,
                "phase": "P",
                "pick_time": "2026-10-29 10:00:10",
                "residual": 0.1,
                "weight": 1.0,
                "is_used_in_solution": True,
                "azimuth": azimut,
                "station_latitude": -30.0,
                "station_longitude": -71.0,
                "raw": {},
            }
            for estacion, azimut in (
                ("A01", 0.0),
                ("A02", 120.0),
                ("A03", 240.0),
            )
        ],
    )
    monkeypatch.setattr(
        results_bp.canonical,
        "leer_estaciones_sin_arribos_eventos",
        lambda *a, **k: [
            {
                "event_id": "seiscomp:000900",
                "network": "C1",
                "station": "A04",
                "raw": {},
            }
        ],
    )

    filas = results_bp._filas_sospechosas_sin_fase(
        tmp_path, "seiscomp", []
    )

    assert [fila["evento"] for fila in filas] == ["seiscomp:000900"]
    assert filas[0]["motivo"] == "sospechosa"
    assert filas[0]["patron"] == "sin_fase"
    assert filas[0]["cruce_eventquery"] == "con_cruce"
    assert filas[0]["sospechoso"] == "Sí"
    assert filas[0]["analista"] == "mdur"
    assert filas[0]["n_usadas"] == 3
    assert filas[0]["n_disponibles"] == 4
    assert filas[0]["contexto"] == "débil"
    assert filas[0]["max_residual_usado"] == "0.10"


def test_solicitar_revision_encola_informe(app, client, login, monkeypatch):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports, "guardar_estado", lambda key, datos: estados.__setitem__(key, dict(datos))
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    encolados = []
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: encolados.append(report_id),
    )

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "formato": "pdf",
            "nota": "Revisar la asociación de las P.",
        },
    )
    assert respuesta.status_code == 200
    report_id = respuesta.get_json()["report_id"]
    assert encolados == [report_id]
    estado = estados[report_id]
    assert estado["job_id"] == job.id
    assert estado["assigned_to_id"] == analista.id
    assert estado["nota"] == "Revisar la asociación de las P."
    assert len(estado["filas"]) == 1
    assert estado["filas"][0]["evento"] == "seiscomp:000001"


def test_solicitar_revision_exige_un_solo_analista(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    login()

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={"fuente": "seiscomp", "eventos": ["0", "1"]},
    )
    assert respuesta.status_code == 400
    assert "un solo analista" in respuesta.get_json()["error"]


def test_solicitar_revision_rechaza_conflicto_y_permite_cerrada(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.flush()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id="seiscomp:000001",
            source_event_id="csn_sc62026vdkls",
            fila_catalogo=0,
        )
    )
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda key, datos: estados.__setitem__(key, dict(datos)),
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay", lambda report_id: None
    )

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={"fuente": "seiscomp", "eventos": ["0"]},
    )
    assert respuesta.status_code == 409
    assert "ya están en revisión" in respuesta.get_json()["error"]

    solicitud.status = "cerrada"
    db.session.commit()
    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={"fuente": "seiscomp", "eventos": ["0"]},
    )
    assert respuesta.status_code == 200
    assert respuesta.get_json()["report_id"]


def test_listado_local_reconoce_bandeja_de_su_contraparte(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000000",
                "source_event_id": "",
                "raw_index": 0,
                "event_time": "2026-10-28 15:23:36",
                "latitude": -52.857,
                "longitude": -71.570,
                "depth_km": 10.0,
                "magnitude": 3.0,
                "magnitude_type": "MLv",
                "analyst": "",
            }
        ],
    )
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,"
        "lon_eventquery,prof_eventquery,mag_eventquery,"
        "tipo_mag_eventquery,fecha_local,lat_local,lon_local,"
        "prof_local,mag_local,tipo_mag_local,analista,dt_seg,"
        "dlat,dlon,dist_km,n_candidatos,fuente\n"
        "0,2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,MLv,"
        "2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,MLv,"
        "mdur,0.0,0.0,0.0,0.0,1,seiscomp\n",
        encoding="utf-8",
    )
    fake = _BandejaFakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    review_drafts.agregar(
        job.id,
        admin.id,
        {
            "fila": {
                "fuente": "eventquery",
                "evento": "eventquery:000000",
                "fecha_hora": "2026-10-28 15:23:36",
                "latitud": -52.857,
                "longitud": -71.570,
            },
            "assigned_to_id": analista.id,
            "kind": "publicacion",
        },
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)

    assert "En bandeja" in html
    assert "Tu bandeja" in html
    assert 'data-sort-value="en_bandeja"' in html
    assert re.search(
        r'class="form-check-input seleccion-revision"(?:(?!>).)*disabled',
        html,
        re.S,
    )
    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "accion": "bandeja",
        },
    )
    assert respuesta.status_code == 409
    assert "bandeja" in respuesta.get_json()["error"]


def test_listado_local_muestra_en_proceso_al_aceptar_referencia(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    jere = User(username="Jere", role="analista", analyst_code="Jere")
    jere.set_password("secret")
    db.session.add(jere)
    db.session.commit()
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000000",
                "source_event_id": "",
                "raw_index": 0,
                "event_time": "2026-10-28 15:23:36",
                "latitude": -52.857,
                "longitude": -71.570,
                "depth_km": 10.0,
                "magnitude": 3.0,
                "magnitude_type": "MLv",
                "analyst": "",
            }
        ],
    )
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,"
        "lon_eventquery,prof_eventquery,mag_eventquery,"
        "tipo_mag_eventquery,fecha_local,lat_local,lon_local,"
        "prof_local,mag_local,tipo_mag_local,analista,dt_seg,"
        "dlat,dlon,dist_km,n_candidatos,fuente\n"
        "0,2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,MLv,"
        "2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,MLv,"
        "mdur,0.0,0.0,0.0,0.0,1,seiscomp\n",
        encoding="utf-8",
    )
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="eventquery",
        created_by_id=admin.id,
        assigned_to_id=jere.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="eventquery",
            event_id="eventquery:000000",
            source_event_id="",
            fila_catalogo=0,
            event_time="2026-10-28 15:23:36",
            latitude=-52.857,
            longitude=-71.570,
            fila={
                "fuente": "eventquery",
                "evento": "eventquery:000000",
            },
        )
    )
    db.session.commit()
    client.post("/logout")
    client.post(
        "/login",
        data={"username": "Jere", "password": "secret"},
    )
    respuesta = client.post(f"/revisiones/{solicitud.id}/aceptar")
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"

    client.post("/logout")
    login()
    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)
    assert "En proceso" in html
    assert 'data-sort-value="en_proceso"' in html


def test_listado_muestra_borrador_y_bandeja_ajena(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    revisor = User(username="revisor", role="analista", analyst_code="revisor")
    analista.set_password("secret")
    revisor.set_password("secret")
    db.session.add_all([analista, revisor])
    db.session.flush()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status="borrador",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id="seiscomp:000001",
            source_event_id="csn_sc62026vdkls",
            fila_catalogo=0,
        )
    )
    db.session.commit()
    fake = _BandejaFakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    review_drafts.agregar(
        job.id,
        revisor.id,
        {
            "fila": {
                "fuente": "seiscomp",
                "evento": "seiscomp:000002",
                "fecha_hora": "2026-10-28 15:23:36",
                "latitud": -52.857,
                "longitud": -71.57,
            },
            "assigned_to_id": revisor.id,
            "kind": "solucion",
        },
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)

    assert "Borrador" in html
    assert 'data-sort-value="borrador"' in html
    assert "tester" in html
    assert "Bandeja de revisor" in html


def test_solicitar_revision_rechaza_evento_en_bandeja_ajena(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    revisor = User(username="revisor", role="analista", analyst_code="revisor")
    analista.set_password("secret")
    revisor.set_password("secret")
    db.session.add_all([analista, revisor])
    db.session.commit()
    fake = _BandejaFakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    review_drafts.agregar(
        job.id,
        revisor.id,
        {
            "fila": {
                "fuente": "seiscomp",
                "evento": "seiscomp:000001",
                "fecha_hora": "2026-10-28 15:23:36",
                "latitud": -52.857,
                "longitud": -71.57,
            },
            "assigned_to_id": revisor.id,
            "kind": "solucion",
        },
    )
    login()

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={"fuente": "seiscomp", "eventos": ["0"]},
    )

    assert respuesta.status_code == 409
    assert "bandeja de revisor" in respuesta.get_json()["error"]


def test_ejecutar_informe_genera_docx(app, client, login, monkeypatch):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda key, datos: estados.__setitem__(key, dict(datos)),
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay", lambda report_id: None
    )
    monkeypatch.setattr(
        availability,
        "resumen_eventos",
        lambda workspace, fuente, event_ids: {
            "seiscomp:000001": {
                "consultadas": 34,
                "disponibles": 28,
                "sin_datos": 6,
                "consultado_en": "2026-11-19T14:59:05+00:00",
            }
        },
    )

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={"fuente": "seiscomp", "eventos": ["0"], "formato": "docx"},
    )
    assert respuesta.status_code == 200
    report_id = respuesta.get_json()["report_id"]

    resultado = review_reports.ejecutar(report_id)
    assert resultado["estado"] == "listo"

    solicitud = ReviewRequest.query.filter_by(job_id=job.id).one()
    assert solicitud.report_format == "docx"
    assert solicitud.report_path.endswith(".docx")
    assert solicitud.events[0].ondas == {
        "consultadas": 34,
        "disponibles": 28,
        "sin_datos": 6,
        "consultado_en": "2026-11-19T14:59:05+00:00",
    }
    ruta = crear_workspace(job.id) / solicitud.report_path
    assert zipfile.is_zipfile(ruta)


def test_revisiones_visibilidad_y_ciclo(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    otro = User(username="otro", role="analista", analyst_code="otro")
    otro.set_password("secret")
    db.session.add_all([analista, otro])
    db.session.flush()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.commit()
    login()

    listado = client.get("/revisiones")
    assert listado.status_code == 200
    assert job.id[:8] in listado.get_data(as_text=True)
    assert client.post(f"/revisiones/{solicitud.id}/aceptar").status_code == 403

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "mdur", "password": "secret"},
    )
    listado = client.get("/revisiones")
    assert job.id[:8] in listado.get_data(as_text=True)
    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 200
    assert "Aceptar solicitud" in detalle.get_data(as_text=True)

    respuesta = client.post(f"/revisiones/{solicitud.id}/aceptar")
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"
    assert solicitud.accepted_at is not None

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar", data={"antecedentes": ""}
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"
    assert solicitud.closing_note is None

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={"antecedentes": "Se revisaron las fases y se confirmó el pick."},
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "cerrada"
    assert solicitud.closed_at is not None
    assert "confirmó el pick" in solicitud.closing_note
    assert solicitud.evidence_path is None

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "otro", "password": "secret"},
    )
    listado = client.get("/revisiones")
    assert job.id[:8] not in listado.get_data(as_text=True)
    assert client.get(f"/revisiones/{solicitud.id}").status_code == 403


def test_revisiones_agrupa_por_trabajo_colapsado_y_marca_estado(
    app, client, login
):
    admin = User.query.filter_by(username="tester").first()
    job_activo = _preparar(app, admin)
    job_cerrado = _preparar(app, admin)
    activa = ReviewRequest(
        job_id=job_activo.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="en_proceso",
        notified_at=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
        accepted_at=datetime(2026, 12, 20, 10, 5, tzinfo=UTC),
        report_format="pdf",
    )
    cerrada_activo = ReviewRequest(
        job_id=job_activo.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="cerrada",
        notified_at=datetime(2026, 12, 19, 9, 0, tzinfo=UTC),
        closed_at=datetime(2026, 12, 19, 11, 0, tzinfo=UTC),
        report_format="pdf",
    )
    cerrada = ReviewRequest(
        job_id=job_cerrado.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="cerrada",
        notified_at=datetime(2026, 12, 18, 8, 0, tzinfo=UTC),
        closed_at=datetime(2026, 12, 18, 9, 0, tzinfo=UTC),
        report_format="pdf",
    )
    db.session.add_all([activa, cerrada_activo, cerrada])
    db.session.commit()
    login()

    html = client.get("/revisiones").get_data(as_text=True)

    assert html.index(f"Trabajo {job_activo.id[:8]}") < html.index(
        f"Trabajo {job_cerrado.id[:8]}"
    )
    assert "grupo-revisiones-activas" in html
    assert "grupo-revisiones-cerradas" in html
    assert "Activas: 1" in html
    assert "Solo cerradas" in html
    assert "grupo-revisiones-resumen" in html
    assert "tabla-revisiones-compacta" in html
    assert "Responsables" in html
    assert "2 solicitudes" in html
    assert "1 solicitud" in html
    assert "En proceso 1" in html
    assert html.count("Cerrada 1") == 2
    assert f"/revisiones/{activa.id}" in html
    assert f"/revisiones/{cerrada_activo.id}" in html
    assert f"/revisiones/{cerrada.id}" in html
    assert re.search(r"<details[^>]*\bopen\b", html) is None

    filtrado = client.get(
        "/revisiones", query_string={"estado": "en_proceso"}
    ).get_data(as_text=True)
    assert job_activo.id[:8] in filtrado
    assert job_cerrado.id[:8] not in filtrado
    assert "grupo-revisiones-cerradas" not in filtrado


def _solicitud_en_proceso(app, eventos: int = 2):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(
        username="mdur",
        role="analista",
        analyst_code="mdur",
        email="mdur@csn.uchile.cl",
    )
    analista.set_password("secret")
    otro = User(username="otro", role="analista", analyst_code="otro")
    otro.set_password("secret")
    db.session.add_all([analista, otro])
    db.session.flush()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status="en_proceso",
        notified_at=utcnow(),
        accepted_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    creados = []
    for indice in range(eventos):
        evento = ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id=f"seiscomp:00000{indice}",
            source_event_id=f"csn_{indice}",
            fila_catalogo=indice,
            event_time="2026-10-28 15:23:36",
            magnitude=3.0,
        )
        db.session.add(evento)
        creados.append(evento)
    db.session.commit()
    return solicitud, creados, analista, otro


def test_cierre_con_evidencia_y_url_por_evento(app, client):
    solicitud, eventos, analista, otro = _solicitud_en_proceso(app)
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})

    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "Evidencia (opcional)" in detalle
    assert f"cambio_{eventos[0].id}" in detalle
    assert f"url_{eventos[0].id}" in detalle
    assert not re.search(
        rf'id="url_{eventos[0].id}"[^>]*disabled', detalle
    )
    assert "Formatos y tamaño permitido" in detalle

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={
            "antecedentes": "Se revisó y se actualizó la magnitud.",
            f"cambio_{eventos[0].id}": "on",
            f"url_{eventos[0].id}": "https://example.org/evento/1",
            "evidencia": (
                io.BytesIO(b"%PDF-1.4 evidencia"),
                "evidencia.pdf",
            ),
        },
        content_type="multipart/form-data",
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "cerrada"
    assert solicitud.evidence_name == "evidencia.pdf"
    assert solicitud.evidence_path
    assert solicitud.evidence_size > 0
    assert solicitud.evidence_sha256
    ruta = ruta_workspace(solicitud.job_id) / solicitud.evidence_path
    assert ruta.is_file()

    db.session.refresh(eventos[0])
    db.session.refresh(eventos[1])
    assert eventos[0].parameters_changed is True
    assert eventos[0].updated_url == "https://example.org/evento/1"
    assert eventos[1].parameters_changed is False
    assert eventos[1].updated_url is None

    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "evidencia.pdf" in detalle
    assert "https://example.org/evento/1" in detalle
    assert "Parámetros actualizados" in detalle

    descarga = client.get(f"/revisiones/{solicitud.id}/evidencia")
    assert descarga.status_code == 200
    assert descarga.data.startswith(b"%PDF")

    client.post("/logout")
    client.post("/login", data={"username": "otro", "password": "secret"})
    assert client.get(f"/revisiones/{solicitud.id}/evidencia").status_code == 403


def test_reabrir_solicitud_cerrada_limpia_cierre_y_conserva_historial(
    app, client
):
    app.config["RCS_REABRIR_REVISIONES_ACTIVO"] = True
    solicitud, eventos, analista, _otro = _solicitud_en_proceso(app)
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={
            "antecedentes": "Cierre equivocado con datos que no corresponden.",
            f"cambio_{eventos[0].id}": "on",
            f"url_{eventos[0].id}": "https://example.org/incorrecto",
            f"observacion_{eventos[0].id}": "Observación equivocada",
            "evidencia": (
                io.BytesIO(b"%PDF-1.4 evidencia equivocada"),
                "equivocada.pdf",
            ),
        },
        content_type="multipart/form-data",
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "cerrada"
    ruta_evidencia = (
        ruta_workspace(solicitud.job_id) / solicitud.evidence_path
    )
    assert ruta_evidencia.is_file()

    client.post("/logout")
    client.post("/login", data={"username": "tester", "password": "secret"})
    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "Reabrir solicitud" in detalle
    assert 'id="motivo-reapertura"' in detalle

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/reabrir",
        data={"motivo": "Cierre aplicado por error a la solicitud equivocada."},
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"
    assert solicitud.closed_at is None
    assert solicitud.closing_note is None
    assert solicitud.evidence_path is None
    assert solicitud.evidence_name is None
    assert solicitud.evidence_size is None
    assert solicitud.evidence_sha256 is None
    assert solicitud.evidence_uploaded_at is None
    assert not ruta_evidencia.exists()

    for evento in eventos:
        db.session.refresh(evento)
        assert evento.parameters_changed is False
        assert evento.unpublished is False
        assert evento.updated_url is None
        assert evento.observation is None

    acciones = [
        fila.action
        for fila in db.session.execute(
            db.select(ReviewRequestHistory)
            .filter_by(request_id=solicitud.id)
            .order_by(ReviewRequestHistory.id)
        ).scalars()
    ]
    assert acciones.count("revision.cerrar") == 1
    assert acciones.count("revision.reabrir") == 1
    reapertura = db.session.execute(
        db.select(ReviewRequestHistory).filter_by(
            request_id=solicitud.id, action="revision.reabrir"
        )
    ).scalar_one()
    assert "solicitud equivocada" in reapertura.meta["motivo"]
    assert reapertura.meta["estado_previo"] == "cerrada"
    assert reapertura.meta["evidencia_previa"]["name"] == "equivocada.pdf"

    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "Reabrir solicitud" not in detalle
    assert "En proceso" in detalle


def test_reabrir_exige_rol_supervisor_o_admin(app, client):
    app.config["RCS_REABRIR_REVISIONES_ACTIVO"] = True
    solicitud, _eventos, _analista, _otro = _solicitud_en_proceso(app)
    solicitud.status = "cerrada"
    solicitud.closed_at = utcnow()
    db.session.commit()
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    respuesta = client.post(
        f"/revisiones/{solicitud.id}/reabrir",
        data={"motivo": "Intento sin permiso."},
    )
    assert respuesta.status_code == 403
    db.session.refresh(solicitud)
    assert solicitud.status == "cerrada"


def test_reabrir_oculto_y_deshabilitado_con_flag_apagado(app, client):
    app.config["RCS_REABRIR_REVISIONES_ACTIVO"] = False
    solicitud, _eventos, _analista, _otro = _solicitud_en_proceso(app)
    solicitud.status = "cerrada"
    solicitud.closed_at = utcnow()
    solicitud.closing_note = "Cierre previo."
    db.session.commit()
    client.post("/logout")
    client.post("/login", data={"username": "tester", "password": "secret"})

    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "Reabrir solicitud" not in detalle
    assert 'id="motivo-reapertura"' not in detalle

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/reabrir",
        data={"motivo": "No debe procesarse con el flag apagado."},
    )
    assert respuesta.status_code == 404
    db.session.refresh(solicitud)
    assert solicitud.status == "cerrada"
    assert solicitud.closed_at is not None
    assert solicitud.closing_note == "Cierre previo."


def test_cierre_exige_url_valida_y_evidencia_opcional(app, client):
    solicitud, eventos, analista, otro = _solicitud_en_proceso(app, eventos=1)
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    evento = eventos[0]
    url = f"/revisiones/{solicitud.id}/cerrar"

    respuesta = client.post(
        url,
        data={
            "antecedentes": "Texto",
            f"cambio_{evento.id}": "on",
            f"url_{evento.id}": "",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"

    respuesta = client.post(
        url,
        data={
            "antecedentes": "Texto",
            f"cambio_{evento.id}": "on",
            f"url_{evento.id}": "ftp://example.org/evento",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"

    respuesta = client.post(
        url,
        data={
            "antecedentes": "Texto",
            f"cambio_{evento.id}": "on",
            f"url_{evento.id}": "https://example.org/evento",
            "evidencia": (io.BytesIO(b"MZ"), "malware.exe"),
        },
        content_type="multipart/form-data",
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"
    assert solicitud.evidence_path is None

    respuesta = client.post(
        url,
        data={
            "antecedentes": "Texto",
            f"cambio_{evento.id}": "on",
            f"url_{evento.id}": "https://example.org/evento",
            f"observacion_{evento.id}": "x" * 1001,
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"

    respuesta = client.post(
        url,
        data={
            "antecedentes": "Texto",
            f"cambio_{evento.id}": "on",
            f"url_{evento.id}": "https://example.org/evento",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "cerrada"
    assert solicitud.evidence_path is None
    db.session.refresh(evento)
    assert evento.parameters_changed is True
    assert evento.updated_url == "https://example.org/evento"


def test_cierre_guarda_url_sin_marcar_cambio(app, client):
    solicitud, eventos, analista, otro = _solicitud_en_proceso(
        app, eventos=1
    )
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    evento = eventos[0]

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={
            "antecedentes": "Se actualizó la URL del evento.",
            f"url_{evento.id}": "https://example.org/evento/actualizado",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    db.session.refresh(evento)
    assert solicitud.status == "cerrada"
    assert evento.parameters_changed is True
    assert (
        evento.updated_url
        == "https://example.org/evento/actualizado"
    )
    detalle = client.get(
        f"/revisiones/{solicitud.id}"
    ).get_data(as_text=True)
    assert "https://example.org/evento/actualizado" in detalle


def test_cierre_permite_evento_despublicado_sin_url(app, client):
    solicitud, eventos, analista, otro = _solicitud_en_proceso(app, eventos=1)
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    evento = eventos[0]

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={
            "antecedentes": "El evento se despublicó al corregir la magnitud.",
            f"cambio_{evento.id}": "on",
            f"despublicado_{evento.id}": "on",
            f"observacion_{evento.id}": "Se retiró de Eventquery.",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    db.session.refresh(evento)
    assert solicitud.status == "cerrada"
    assert evento.parameters_changed is True
    assert evento.unpublished is True
    assert evento.updated_url is None
    assert evento.observation == "Se retiró de Eventquery."

    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "Despublicado" in detalle
    assert "Se retiró de Eventquery." in detalle


def test_cierre_permite_despublicado_sin_cambio(app, client):
    solicitud, eventos, analista, otro = _solicitud_en_proceso(app, eventos=1)
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    evento = eventos[0]

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={
            "antecedentes": "El evento se retiró de Eventquery.",
            f"despublicado_{evento.id}": "on",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    db.session.refresh(evento)
    assert solicitud.status == "cerrada"
    assert evento.parameters_changed is False
    assert evento.unpublished is True
    assert evento.updated_url is None


def test_cierre_rechaza_evidencia_demasiado_grande(app, client, monkeypatch):
    solicitud, eventos, analista, otro = _solicitud_en_proceso(app, eventos=1)
    app.config["RCS_EVIDENCIA_MAX_MB"] = 1
    client.post("/logout")
    client.post("/login", data={"username": "mdur", "password": "secret"})
    evento = eventos[0]

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/cerrar",
        data={
            "antecedentes": "Texto",
            f"cambio_{evento.id}": "on",
            f"url_{evento.id}": "https://example.org/evento",
            "evidencia": (
                io.BytesIO(b"x" * (2 * 1024 * 1024)),
                "grande.pdf",
            ),
        },
        content_type="multipart/form-data",
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"
    assert solicitud.evidence_path is None


def test_ejecutar_informe_crea_solicitud_con_pdf(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    admin.email = "revisor@csn.uchile.cl"
    job = _preparar(app, admin)
    analista = User(
        username="mdur",
        role="analista",
        analyst_code="mdur",
        email="mdur@csn.uchile.cl",
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda key, datos: estados.__setitem__(key, dict(datos)),
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay", lambda report_id: None
    )

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "formato": "pdf",
            "notificar": "1",
        },
    )
    assert respuesta.status_code == 200
    report_id = respuesta.get_json()["report_id"]

    resultado = review_reports.ejecutar(report_id)
    assert resultado["estado"] == "listo"

    solicitud = ReviewRequest.query.filter_by(job_id=job.id).one()
    assert solicitud.status == "borrador"
    assert solicitud.assigned_to_id == analista.id
    assert solicitud.created_by_id == admin.id
    assert solicitud.report_format == "pdf"
    assert [evento.event_id for evento in solicitud.events] == [
        "seiscomp:000001"
    ]
    assert solicitud.events[0].fila_catalogo == 0
    assert solicitud.events[0].analyst == "mdur"
    ruta = crear_workspace(job.id) / solicitud.report_path
    assert ruta.is_file()
    assert ruta.read_bytes().startswith(b"%PDF")
    assert solicitud.email_sent_at is None
    assert solicitud.email_skipped is False
    correo = (
        crear_workspace(job.id)
        / "revisiones"
        / f"correo_{solicitud.id}.eml"
    )
    assert not correo.exists()

    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 200
    html = detalle.get_data(as_text=True)
    assert "Borrador pendiente de envío" in html
    assert "He revisado el PDF" in html
    assert f'href="/revisiones/{solicitud.id}/pdf"' in html

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={
            "revisado": "1",
            "notificar": "1",
            "adjuntar_pdf": "1",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"
    assert solicitud.email_sent_at is not None
    assert solicitud.email_to == "mdur@csn.uchile.cl"
    assert correo.is_file()
    assert b"Bcc: revisor@csn.uchile.cl" in correo.read_bytes()
    notificacion = db.session.execute(
        db.select(ReviewRequestNotification).filter_by(
            request_id=solicitud.id
        )
    ).scalar_one()
    assert notificacion.status == "enviado"
    assert notificacion.sender_id == admin.id
    destinatarios = db.session.execute(
        db.select(ReviewRequestNotificationRecipient).filter_by(
            notification_id=notificacion.id
        )
    ).scalars().all()
    assert {
        (fila.kind, fila.email, fila.user_id) for fila in destinatarios
    } == {
        ("to", "mdur@csn.uchile.cl", analista.id),
        ("bcc", "revisor@csn.uchile.cl", admin.id),
    }

    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 200
    html = detalle.get_data(as_text=True)
    assert "Solicitud #" in html
    assert "Correo de notificación" in html
    assert "mdur@csn.uchile.cl" in html
    assert "Borrador pendiente de envío" not in html


def test_ejecutar_informe_sin_notificar_crea_solicitud_sin_correo(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(
        username="mdur",
        role="analista",
        analyst_code="mdur",
        email="mdur@csn.uchile.cl",
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda key, datos: estados.__setitem__(key, dict(datos)),
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay", lambda report_id: None
    )

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "formato": "pdf",
            "notificar": "0",
        },
    )
    assert respuesta.status_code == 200
    report_id = respuesta.get_json()["report_id"]

    resultado = review_reports.ejecutar(report_id)
    assert resultado["estado"] == "listo"

    solicitud = ReviewRequest.query.filter_by(job_id=job.id).one()
    assert solicitud.status == "borrador"
    assert solicitud.email_sent_at is None
    assert solicitud.email_error is None

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={"revisado": "1", "notificar": "0"},
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"
    assert solicitud.email_sent_at is None
    assert solicitud.email_error is None
    assert solicitud.email_skipped is True
    notificacion = db.session.execute(
        db.select(ReviewRequestNotification).filter_by(
            request_id=solicitud.id
        )
    ).scalar_one()
    assert notificacion.status == "omitido"
    assert notificacion.sender_id == admin.id
    assert notificacion.recipients == []
    correo = (
        crear_workspace(job.id)
        / "revisiones"
        / f"correo_{solicitud.id}.eml"
    )
    assert not correo.exists()

    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 200
    html = detalle.get_data(as_text=True)
    assert "No enviada" in html
    assert "sin notificar por correo" in html


def test_analista_ve_solo_sus_eventos_y_no_puede_pedir_revision(app, client):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)

    analista = User(username="analista", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.flush()
    job.created_by_id = analista.id
    db.session.commit()

    client.post("/login", data={"username": "analista", "password": "secret"})

    listado = client.get(f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos")
    assert listado.status_code == 200
    html = listado.get_data(as_text=True)
    assert "csn_sc62026vdkls" in html
    assert "csn_otro" not in html
    assert "Pedir revisión" not in html

    propio = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )
    assert propio.status_code == 200
    ajeno = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/1"
    )
    assert ajeno.status_code == 403

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={"fuente": "seiscomp", "evento": "seiscomp:000001"},
    )
    assert respuesta.status_code == 403


def test_listado_y_detalle_reutilizan_la_clasificacion_sospechoso(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    workspace = crear_workspace(job.id)
    (workspace / "datos").mkdir(exist_ok=True)
    (workspace / "resultados").mkdir(exist_ok=True)
    (workspace / "datos" / "seiscomp_parametros.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,M,mdur\n"
        "1,2026-10-28 15:23:36,-52.857,-71.570,10.0,3.0,M,otro\n",
        encoding="utf-8",
    )
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "seiscomp": {
                        "archivo": "datos/seiscomp_parametros.csv",
                        "filas": 2,
                        "columnas": [
                            "",
                            "Fecha_Hora",
                            "Latitud",
                            "Longitud",
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    def _clasificar(*_args, **_kwargs):
        return (
            [
                {
                    "latitud": -52.857,
                    "longitud": -71.570,
                    "sospechoso": True,
                    "residuo_km": 39.4,
                    "perp_km": 34.6,
                    "along_km": 250.0,
                }
            ],
            {"id": "perfil-prueba"},
        )

    monkeypatch.setattr(
        "app.blueprints.results.clasificar_eventos", _clasificar
    )
    monkeypatch.setattr(
        "app.blueprints.results.panels.cargar",
        lambda *_args, **_kwargs: {
            "eventos": [
                {
                    "origen": {
                        "tabla": "catalogos",
                        "opcion": "seiscomp",
                        "fila": 0,
                    },
                    "sospechoso": True,
                    "residuo_km": 39.4,
                    "perp_km": 34.6,
                    "perfil": "perfil-prueba",
                }
            ]
        },
    )
    login()

    listado = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    )
    html = listado.get_data(as_text=True)
    assert "Sospechosa" in html
    assert "slab 39.4 km" in html
    assert "Localización" in html
    assert "Residual extremo" in html
    assert "Residual extremo: supera 60 s" in html
    assert "Fase fuerte" in html
    assert "Prioridad informativa" in html

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )
    html = detalle.get_data(as_text=True)
    assert "sospechosa" in html
    assert "residuo al slab 39.4 km" in html
    assert "Estación observada" in html
    assert "Fase fuerte" in html
    assert "Ver planta y perfil" not in html
    assert "Ver tiempos de llegada" not in html
    assert "Ver evidencia del indicio" in html
    assert "Evidencia principal:" in html
    assert 'id="planta-perfil"' in html
    assert "modal-tiempos" in html
    assert "tiempos-llegada-datos" in html
    assert "Peso (0-4)" in html
    assert "Original:" in html

    listado = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    )
    html = listado.get_data(as_text=True)
    assert "Mapa</a>" not in html
    assert "#indicios-fases" in html


class _BandejaFakeRedis:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None):
        self.datos[clave] = valor

    def delete(self, clave):
        self.datos.pop(clave, None)

    def expire(self, clave, ttl):
        return clave in self.datos

    def ttl(self, clave):
        return 43200

    def scan_iter(self, match=None, count=None):
        import fnmatch

        for clave in list(self.datos):
            if match is None or fnmatch.fnmatch(clave, match):
                yield clave


def test_solicitar_revision_agrega_a_la_bandeja(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    fake = _BandejaFakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    login()

    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "accion": "bandeja",
        },
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.get_json()
    assert cuerpo["estado"] == "bandeja"
    assert cuerpo["total"] == 1
    with app.app_context():
        items = review_drafts.listar(job.id, admin.id)
        assert len(items) == 1
        assert items[0]["fila"]["evento"] == "seiscomp:000001"
        assert items[0]["assigned_to_id"] == analista.id
        assert items[0]["kind"] == "solucion"

    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)
    assert "En bandeja" in html
    assert "Tu bandeja" in html
    assert 'data-sort-value="en_bandeja"' in html
    assert re.search(
        r'class="form-check-input seleccion-revision"(?:(?!>).)*disabled',
        html,
        re.S,
    )

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    ).get_data(as_text=True)
    assert "Este evento está en una bandeja de revisión" in detalle
    assert "Tu bandeja" in detalle
    assert "Solicitar revisión" not in detalle


def test_editar_borrador_regenera_docx_y_cambia_responsable(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(
        username="mdur",
        role="analista",
        analyst_code="mdur",
        email="mdur@csn.uchile.cl",
    )
    analista.set_password("secret")
    nuevo = User(
        username="nuevo-responsable",
        role="analista",
        analyst_code="nuevo",
        email="nuevo@csn.uchile.cl",
    )
    nuevo.set_password("secret")
    db.session.add_all([analista, nuevo])
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda key, datos: estados.__setitem__(key, dict(datos)),
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay", lambda report_id: None
    )
    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "formato": "pdf",
        },
    )
    report_id = respuesta.get_json()["report_id"]
    assert review_reports.ejecutar(report_id)["estado"] == "listo"
    solicitud = ReviewRequest.query.filter_by(job_id=job.id).one()
    workspace = crear_workspace(job.id)
    anterior = workspace / solicitud.report_path
    assert anterior.is_file()
    assert anterior.suffix == ".pdf"

    detalle = client.get(f"/revisiones/{solicitud.id}").get_data(as_text=True)
    assert "Editar borrador" in detalle
    assert 'name="nota"' in detalle
    assert 'name="formato"' in detalle
    assert 'name="asignado"' in detalle
    assert f'<option value="{nuevo.id}"' in detalle
    assert "Guardar y regenerar" in detalle

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/editar",
        data={
            "nota": "Nota editada del revisor",
            "formato": "docx",
            "asignado": str(nuevo.id),
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "borrador"
    assert solicitud.note == "Nota editada del revisor"
    assert solicitud.assigned_to_id == nuevo.id
    assert solicitud.report_format == "docx"
    actual = workspace / solicitud.report_path
    assert actual.is_file()
    assert actual.suffix == ".docx"
    assert not anterior.exists()

    documento = Document(actual)
    textos = [parrafo.text for parrafo in documento.paragraphs]
    for tabla in documento.tables:
        for fila in tabla.rows:
            for celda in fila.cells:
                textos.append(celda.text)
    assert "Nota editada del revisor" in "\n".join(textos)
    assert "nuevo-responsable" in "\n".join(textos)


def test_no_se_edita_una_solicitud_ya_enviada(
    app, client, login, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    analista = User(
        username="mdur",
        role="analista",
        analyst_code="mdur",
        email="mdur@csn.uchile.cl",
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda key, datos: estados.__setitem__(key, dict(datos)),
    )
    monkeypatch.setattr(
        review_reports, "leer_estado", lambda key: estados.get(key)
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay", lambda report_id: None
    )
    respuesta = client.post(
        f"/jobs/{job.id}/indicios/revision",
        data={
            "fuente": "seiscomp",
            "eventos": ["0"],
            "formato": "pdf",
        },
    )
    report_id = respuesta.get_json()["report_id"]
    assert review_reports.ejecutar(report_id)["estado"] == "listo"
    solicitud = ReviewRequest.query.filter_by(job_id=job.id).one()
    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={"revisado": "1", "notificar": "0"},
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/editar",
        data={
            "nota": "No debería cambiar",
            "formato": "docx",
            "asignado": str(analista.id),
        },
    )
    assert respuesta.status_code == 403
    db.session.refresh(solicitud)
    assert solicitud.note != "No debería cambiar"


def test_listado_y_detalle_muestran_mina_cercana(
    app, client, login, tmp_path
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    _configurar_mina(app, tmp_path)
    login()

    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)
    assert "Mina cercana" in html
    assert "Mina Test" in html

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    ).get_data(as_text=True)
    assert "Mina cercana:" in detalle
    assert "Mina Test" in detalle
    assert 'id="mapa-mina"' in detalle
    assert "minas_mapa.js" in detalle


def test_informe_incluye_mina_cercana(app, tmp_path):
    _configurar_mina(app, tmp_path)
    fila = {
        "evento": "seiscomp:000001",
        "latitud": -52.857,
        "longitud": -71.570,
        "profundidad_km": 10.0,
        "magnitud": 3.0,
        "cruce_eventquery": "con_cruce",
        "sospechoso": "No",
    }

    resumen = dict(review_report._resumen({"fila": fila}))

    assert resumen["Mina cercana"].startswith("Mina Test")


def test_listado_indica_preferente_sobre_otra_fuente(app, client, login):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    workspace = ruta_workspace(job.id)
    evento = _evento(
        "mdur",
        event_id="seiscomp:000001",
        source_event_id="csn_sc62026vdkls",
        raw_index=0,
    )
    evento.update(
        {
            "event_time": "2026-12-14 21:11:55",
            "latitude": -30.104,
            "longitude": -71.181,
        }
    )
    seisan = {
        **evento,
        "source_id": "seisan",
        "event_id": "seisan:000005",
        "source_event_id": "seisan-5",
        "event_time": "2026-12-14 21:11:56",
        "latitude": -30.126,
        "longitude": -71.257,
        "raw_index": 5,
    }
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"), [evento]
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"), [seisan]
    )
    arribos = [
        _arribo(
            "seiscomp:000001",
            f"S{indice}",
            -29.8 + 0.2 * indice,
            -71.181,
            f"2026-12-14 21:16:{10 + indice:02d}",
            240.0 - indice * 10,
        )
        for indice in range(5)
    ]
    canonical.escribir_registros(
        canonical.ruta_arribos(workspace, "seiscomp"), arribos
    )
    columnas = [
        "n_fila_eventquery",
        "fecha_eventquery",
        "lat_eventquery",
        "lon_eventquery",
        "fecha_local",
        "lat_local",
        "lon_local",
        "analista",
        "dt_seg",
        "dist_km",
        "fuente",
    ]
    for fuente, fila in (
        (
            "seiscomp",
            {
                "n_fila_eventquery": "500",
                "fecha_eventquery": "2026-12-14 21:11:55",
                "lat_eventquery": "-30.100",
                "lon_eventquery": "-71.180",
                "fecha_local": "2026-12-14 21:11:55",
                "lat_local": "-30.104",
                "lon_local": "-71.181",
                "analista": "mdur",
                "dt_seg": "0.0",
                "dist_km": "0.455",
                "fuente": "seiscomp",
            },
        ),
        (
            "seisan",
            {
                "n_fila_eventquery": "500",
                "fecha_eventquery": "2026-12-14 21:11:55",
                "lat_eventquery": "-30.100",
                "lon_eventquery": "-71.180",
                "fecha_local": "2026-12-14  21:11:56",
                "lat_local": "-30.126",
                "lon_local": "-71.257",
                "analista": "mdur",
                "dt_seg": "1.0",
                "dist_km": "7.951",
                "fuente": "seisan",
            },
        ),
    ):
        with (workspace / "datos" / f"atribucion_{fuente}.csv").open(
            "w", encoding="utf-8", newline=""
        ) as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=columnas)
            escritor.writeheader()
            escritor.writerow(fila)
    indicios.generar_indicios(workspace, ["seiscomp"], job_id=job.id)
    login()

    html = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "todos"},
    ).get_data(as_text=True)

    assert "Preferente sobre Seisan" in html
    assert "También cruza: Seisan" in html
    assert "seisan:000005" in html


def test_listado_marca_alerta_solo_en_sin_cruce_con_posible_relacion(
    app, client, login
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    workspace = ruta_workspace(job.id)
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "fecha_local,lat_local,lon_local\n"
        "2020-01-01 00:00:00,10.0,10.0\n",
        encoding="utf-8",
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000010",
                "source_event_id": "",
                "event_time": "2026-10-28 15:23:40",
                "latitude": -52.857,
                "longitude": -71.570,
                "depth_km": 10.0,
                "magnitude": 3.0,
                "magnitude_type": "MLv",
                "analyst": "",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )
    indicios.generar_indicios(workspace, ["seiscomp"], job_id=job.id)
    login()

    html = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "todos"},
    ).get_data(as_text=True)

    assert html.count('aria-label="Posible relación con un evento publicado"') == 1
    assert html.count("pudo cambiar") == 2
    assert "No se detectó una solución local similar en tiempo y espacio" in html


def test_detalle_solicitud_muestra_mina_cercana(
    app, client, login, tmp_path
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    _configurar_mina(app, tmp_path)
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        status="borrador",
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id="seiscomp:000001",
            source_event_id="csn_sc62026vdkls",
            fila_catalogo=0,
            latitude=-52.857,
            longitude=-71.570,
            depth_km=10.0,
        )
    )
    db.session.commit()
    login()

    html = client.get(
        f"/revisiones/{solicitud.id}"
    ).get_data(as_text=True)

    assert "Mina cercana" in html
    assert "Mina Test" in html


def test_detalle_evento_con_perfil_numpy_y_mina(
    app, client, login, tmp_path, monkeypatch
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    _configurar_mina(app, tmp_path)
    perfil = {
        "id": "P001",
        "topo_p": np.array([0.0, 100.0]),
        "topo_alt": np.array([0.0, 2000.0]),
        "slab": {
            "p": np.array([0.0, 100.0]),
            "depth": np.array([10.0, 20.0]),
        },
    }
    monkeypatch.setattr(
        "app.blueprints.results.clasificar_eventos",
        lambda *args, **kwargs: ([], perfil),
    )
    monkeypatch.setattr(
        "app.blueprints.results.proyectar_en_perfil",
        lambda *args, **kwargs: (0.0, 50.0),
    )
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Mina Test" in html
    assert 'id="mapa-mina"' in html

def test_analista_ve_advertencia_de_solucion_preferente_ajena(app, client):
    from app.models import User as Usuario

    admin = Usuario.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    workspace = ruta_workspace(job.id)

    def _evento_local(analyst, event_id, source_event_id, event_time, lat, lon, raw):
        return {
            "source_id": "seiscomp",
            "event_id": event_id,
            "source_event_id": source_event_id,
            "event_time": event_time,
            "latitude": lat,
            "longitude": lon,
            "depth_km": 10.0,
            "magnitude": 3.0,
            "analyst": analyst,
            "raw_index": raw,
            "raw": {},
        }

    eatl = _evento_local(
        "eatl", "seiscomp:000022", "csn_sc62026xmsjy",
        "2026-12-01 04:31:19", -30.467, -69.316, 0,
    )
    jere = _evento_local(
        "Jere", "seiscomp:000023", "csn_sc62026xmskm",
        "2026-12-01 04:31:21", -30.344, -69.396, 1,
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"), [eatl, jere]
    )
    arribos = []
    for evento in (eatl, jere):
        for indice, residual in enumerate((240.0, 230.0, 220.0, 210.0, 200.0)):
            arribos.append(
                _arribo(
                    evento["event_id"],
                    f"S{indice}",
                    evento["latitude"] + 0.2 * indice,
                    evento["longitude"],
                    evento["event_time"].replace("04:31", "04:36"),
                    residual,
                )
            )
    canonical.escribir_registros(
        canonical.ruta_arribos(workspace, "seiscomp"), arribos
    )
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "7,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,N,"
        "2026-12-01 04:31:19,-30.467,-69.316,6.1,3.6,MLv,"
        "eatl,0.0,0.003,0.004,0.508,2,seiscomp\n"
        "7,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,N,"
        "2026-12-01 04:31:21,-30.344,-69.396,153.7,4.0,MLv,"
        "Jere,2.0,0.126,0.076,15.793,2,seiscomp\n",
        encoding="utf-8",
    )
    (workspace / "datos" / "seiscomp_parametros.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-12-01 04:31:19,-30.467,-69.316,6.1,3.6,MLv,eatl\n"
        "1,2026-12-01 04:31:21,-30.344,-69.396,153.7,4.0,MLv,Jere\n",
        encoding="utf-8",
    )
    indicios.generar_indicios(workspace, ["seiscomp"], job_id=job.id)

    analista = Usuario(
        username="gjerez", role="analista", analyst_code="Jere"
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.flush()
    job.created_by_id = analista.id
    db.session.commit()
    client.post("/login", data={"username": "gjerez", "password": "secret"})

    listado = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "todos"},
    )
    assert listado.status_code == 200
    html = listado.get_data(as_text=True)
    assert "seiscomp:000023" in html
    assert "seiscomp:000022" not in html
    assert "Preferente:" in html
    assert "01/12 04:31:19" in html
    assert "eatl" in html

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/1"
    )
    assert detalle.status_code == 200
    detalle_html = detalle.get_data(as_text=True)
    assert "Cruce no preferente" in detalle_html
    assert "eatl" in detalle_html
    assert "seiscomp:000022" in detalle_html
    assert "como publicado" in detalle_html
    assert client.get(
        f"/jobs/{job.id}/resultados/catalogos/seiscomp/0"
    ).status_code == 403

    client.post("/logout")
    client.post("/login", data={"username": "tester", "password": "secret"})
    admin_html = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={"fuente": "seiscomp", "alcance": "todos"},
    ).get_data(as_text=True)
    assert "seiscomp:000022" in admin_html
    assert "Preferente:" in admin_html
    assert "Preferente · 01/12 04:31:19" in admin_html
    assert "Con cruce preferente" in admin_html
    assert "Con cruce no preferente" in admin_html

    solo_preferente = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={
            "fuente": "seiscomp",
            "alcance": "todos",
            "cruce": "con_cruce_preferente",
        },
    ).get_data(as_text=True)
    assert "seiscomp:000022" in solo_preferente
    assert "seiscomp:000023" not in solo_preferente

    solo_no_preferente = client.get(
        f"/jobs/{job.id}/indicios",
        query_string={
            "fuente": "seiscomp",
            "alcance": "todos",
            "cruce": "con_cruce_no_preferente",
        },
    ).get_data(as_text=True)
    assert "seiscomp:000023" in solo_no_preferente
    assert "seiscomp:000022" not in solo_no_preferente
    assert "Preferente: eatl" in solo_no_preferente
    assert "01/12 04:31:19" in solo_no_preferente


def test_revision_de_eventos_muestra_solicitud_de_otro_trabajo(
    app, client, login
):
    admin = User.query.filter_by(username="tester").first()
    job = _preparar(app, admin)
    job_anterior = Job(
        id=nuevo_uuid(),
        status="done",
        period_start=None,
        period_end=None,
        created_by_id=admin.id,
    )
    db.session.add(job_anterior)
    db.session.commit()
    solicitud = ReviewRequest(
        job_id=job_anterior.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id="seiscomp:000001",
            source_event_id="csn_sc62026vdkls",
            fila_catalogo=0,
            event_time="2026-10-28 15:23:36",
            latitude=-52.857,
            longitude=-71.570,
        )
    )
    db.session.commit()
    login()

    html = client.get(
        f"/jobs/{job.id}/indicios?fuente=seiscomp&alcance=todos"
    ).get_data(as_text=True)

    assert "Notificada" in html
    assert f"Trabajo {job_anterior.id[:8]}" in html
