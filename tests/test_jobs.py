"""Pruebas del alta, seguimiento y descargas de trabajos."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import Job, JobArtifact, JobSource, JobStep, nuevo_uuid
from app.services.workspace import crear_workspace


def test_nuevo_requiere_login(client):
    respuesta = client.get("/jobs/new")

    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]


def test_cancelar_trabajo_en_cola(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="queued",
    )
    db.session.add(job)
    db.session.commit()

    respuesta = client.post(f"/jobs/{job.id}/cancelar")

    assert respuesta.status_code == 302
    db.session.expire_all()
    assert db.session.get(Job, job.id).status == "cancelled"


def test_estado_devuelve_la_pagina_para_htmx(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="running",
        progress=42,
        current_step="Comparando",
    )
    db.session.add(job)
    db.session.commit()

    respuesta = client.get(f"/jobs/{job.id}/estado")

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'id="job-page"' in html
    assert "42%" in html


def test_descarga_valida_y_bloquea_traversal(app, client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    (workspace / "resultados").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados" / "ok.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    bueno = JobArtifact(job_id=job.id, tipo="resultado", ruta="resultados/ok.csv", size=8)
    malo = JobArtifact(job_id=job.id, tipo="resultado", ruta="../fuera.csv", size=8)
    db.session.add_all([bueno, malo])
    db.session.commit()

    respuesta = client.get(f"/jobs/{job.id}/descargar/{bueno.id}")
    assert respuesta.status_code == 200
    assert "attachment" in respuesta.headers["Content-Disposition"]

    respuesta = client.get(f"/jobs/{job.id}/descargar/{malo.id}")
    assert respuesta.status_code == 404


def test_detalle_muestra_advertencias_de_fuentes(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="queued",
        current_step="En cola",
    )
    db.session.add(job)
    db.session.add(
        JobSource(
            job_id=job.id,
            kind="central",
            alias="Central",
            format="local_db",
            role="local_principal",
            status="ok",
            message=(
                "La base central no tiene eventos en el período seleccionado."
            ),
        )
    )
    db.session.commit()

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Advertencias de fuentes" in html
    assert "no tiene eventos" in html


def test_detalle_muestra_coincidencias_extra(
    client, login, monkeypatch
):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 11, 1, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    carpeta = workspace / "resultados" / "indicios"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "resumen.json").write_text(
        json.dumps(
            {
                "esquema": 7,
                "fuentes": {"seiscomp": {"eventos": 2}},
                "total": {
                    "eventos_referencia": 2,
                    "referencias_con_cruce": 2,
                    "referencias_sin_cruce": 0,
                    "soluciones_con_cruce": 3,
                    "coincidencias_extra": 1,
                },
            }
        ),
        encoding="utf-8",
    )
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    (datos / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,fecha_local,lat_local,"
        "lon_local,analista,dt_seg,dist_km,fuente\n"
        "10,2026-11-01 00:00:00,2026-11-01 00:00:01,-30.0,-71.0,"
        "ana,1.0,0.4,seiscomp\n"
        "10,2026-11-01 00:00:00,2026-11-01 00:00:02,-30.0,-71.0,"
        "ana,2.0,0.5,seiscomp\n",
        encoding="utf-8",
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000005",
                "event_time": "2026-11-03 11:51:23",
                "latitude": -22.59,
                "longitude": -68.8,
                "depth_km": 42.0,
                "magnitude": 2.6,
                "magnitude_type": "MLv",
                "raw_index": 5,
                "raw": {"Referencia": "18 km al SE de Calama"},
            }
        ],
    )

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Ver extras" in html
    assert "Coincidencias extra" in html
    assert "1 extra" in html
    assert "2026-11-01 00:00:00 · fila 10" in html
    assert "Ver sin cruce" in html
    assert "2026-11-03 11:51:23" in html
    assert "Sin evento local dentro de 120 s y 50 km" in html
    assert "<th>Fila</th>" not in html
    assert "Acciones" in html
    assert "sin-cruce-detalle" in html

    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000007",
                "event_time": "2026-11-03 11:51:19",
                "latitude": -22.59,
                "longitude": -68.81,
                "depth_km": 40.5,
                "magnitude": 2.7,
                "magnitude_type": "MLv",
                "analyst": "tark",
                "raw_index": 7,
                "raw": {"Referencia": "15 km al SE de Calama"},
            }
        ],
    )

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Comparar" in html
    assert "Comparación · eventquery:000005" in html
    assert "Abrir en Eventquery" in html
    assert "Abrir evento local" in html
    assert 'target="_blank"' not in html
    assert "40.5" in html
    assert "1.0 km" in html
    assert "tark" in html
    assert "Fuera del cruce estricto" in html
    assert "informe de cobertura" in html
    assert "Ver mapa comparativo" in html
    assert "data-mapa-cruce-estado" in html
    assert "data-mapa-cruce-reintentar" in html
    assert "Reintentar" in html
    assert f"/jobs/{job.id}/indicios/sin-cruce/5/mapa.png" in html
    sin_cruce_html = html[html.index('id="sin-cruce-detalle"'):]
    assert "<th>Fuente</th>" in sin_cruce_html
    assert "SeisComp" in sin_cruce_html

    from app.blueprints import results as results_bp

    monkeypatch.setattr(
        results_bp,
        "mapa_comparacion_cruce",
        lambda *args, **kwargs: b"\x89PNG\r\n\x1a\n",
    )
    imagen = client.get(f"/jobs/{job.id}/indicios/sin-cruce/5/mapa.png")
    assert imagen.status_code == 200
    assert imagen.mimetype == "image/png"
    assert imagen.data.startswith(b"\x89PNG")
    assert (
        client.get(f"/jobs/{job.id}/indicios/sin-cruce/99/mapa.png").status_code
        == 404
    )


def test_detalle_sin_coincidencias_extra_no_muestra_boton(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 11, 1, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    carpeta = workspace / "resultados" / "indicios"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "resumen.json").write_text(
        json.dumps(
            {
                "esquema": 7,
                "fuentes": {},
                "total": {
                    "eventos_referencia": 1,
                    "referencias_con_cruce": 1,
                    "referencias_sin_cruce": 0,
                    "soluciones_con_cruce": 1,
                    "coincidencias_extra": 0,
                },
            }
        ),
        encoding="utf-8",
    )

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Ver extras" not in html


def test_detalle_no_ofrece_reanalizar(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)
    assert "Re-analizar" not in html
    assert 'id="modalReanalizar"' not in html

    respuesta = client.post(f"/jobs/{job.id}/reanalizar")
    assert respuesta.status_code == 404
    assert db.session.get(Job, job.id).status == "done"


def test_detalle_valida_fuente_directa_sin_mensaje(
    app, client, login, monkeypatch
):
    from app.services import source_status

    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 11, 1, tzinfo=UTC),
        period_end=datetime(2026, 11, 12, 23, 59, 59, tzinfo=UTC),
        status="done",
        current_step="Terminado",
    )
    db.session.add(job)
    source = JobSource(
        job_id=job.id,
        kind="central",
        alias="Central",
        format="local_db",
        role="local_secundaria",
        status="ok",
    )
    db.session.add(source)
    db.session.commit()

    class _Falso:
        source_id = ""

        def validar_periodo(self, job, rango=None):
            return {
                "ok": True,
                "errores": [],
                "advertencias": [
                    "La base central no tiene eventos en el período seleccionado."
                ],
                "eventos": 0,
            }

    monkeypatch.setattr(
        source_status, "obtener_adaptador", lambda formato: _Falso()
    )

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Advertencias de fuentes" in html
    assert "no tiene eventos" in html
    db.session.expire_all()
    source = db.session.get(JobSource, source.id)
    assert "no tiene eventos" in source.message


def test_subida_manual_de_catalogos_retirada(client, login):
    login()

    assert client.get("/jobs/new/subir").status_code == 404
    assert client.post("/jobs/new/subir").status_code == 404
    dashboard = client.get("/").get_data(as_text=True)
    assert "/jobs/new/subir" not in dashboard
    assert "Subir catálogos" not in dashboard


def test_jobs_new_redirige_a_solicitud(client, login):
    login()

    respuesta = client.get("/jobs/new")

    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith("/solicitudes/nueva")


def test_dashboard_muestra_descargas_en_curso(client, login):
    from app.models import CatalogRequest

    login()
    solicitud = CatalogRequest(
        id=nuevo_uuid(),
        mode="ssh",
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status="running",
        current_step="Descargando catálogos",
        server="10.54.217.9",
        remote_user="sysopr",
    )
    db.session.add(solicitud)
    db.session.commit()

    html = client.get("/").get_data(as_text=True)

    assert "Preparando catálogos" in html
    assert "Descargando catálogos" in html
    assert f"/solicitudes/{solicitud.id}" in html

    solicitud.status = "failed"
    solicitud.error = "Fallo de prueba"
    db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "Descarga fallida" in html


def test_detalle_explica_pasos_omitidos(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="queued",
    )
    db.session.add(job)
    db.session.add_all(
        [
            JobStep(
                job_id=job.id,
                orden=1,
                script="revisar_excluidos",
                status="skipped",
            ),
            JobStep(
                job_id=job.id,
                orden=2,
                script="otro_paso",
                status="skipped",
            ),
            JobStep(
                job_id=job.id,
                orden=3,
                script="enriquecer_residuales",
                status="skipped",
            ),
        ]
    )
    db.session.commit()

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Omitido" in html
    assert "sin excluidos" in html
    assert "no aplica" in html
    assert "sin residuales" in html


def test_detalle_muestra_tarjeta_excluidos(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "excluidos.csv").write_text(
        ",Fecha_Hora,Analista\n0,2026-10-01  00:00:00,ana\n",
        encoding="utf-8",
    )
    resultados = workspace / "resultados"
    resultados.mkdir(exist_ok=True)
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {},
                "no_actualizados": {},
                "repetidos": {},
                "catalogos": {},
            }
        ),
        encoding="utf-8",
    )

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Excluidos" in html
    assert "Solo listado, sin mapas" in html
    assert f"/jobs/{job.id}/resultados/excluidos" in html


def test_detalle_muestra_posible_relacion_ampliada(client, login, monkeypatch):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 11, 1, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    carpeta = workspace / "resultados" / "indicios"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "resumen.json").write_text(
        json.dumps(
            {
                "esquema": 9,
                "fuentes": {"seiscomp": {"eventos": 1}},
                "total": {
                    "eventos_referencia": 1,
                    "referencias_con_cruce": 0,
                    "referencias_sin_cruce": 1,
                    "soluciones_con_cruce": 0,
                    "coincidencias_extra": 0,
                },
            }
        ),
        encoding="utf-8",
    )
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    (datos / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "955,2026-11-24 20:27:56,-30.980,-71.430,51.2,4.4,Mw,N,"
        "2026-11-24 20:27:57,-30.972,-71.426,49.7,4.4,MLv,tark,"
        "1.0,0.008,0.004,0.968,1,seiscomp\n",
        encoding="utf-8",
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000956",
                "event_time": "2026-11-24 20:28:18",
                "latitude": -32.59,
                "longitude": -71.22,
                "depth_km": 50.0,
                "magnitude": 3.5,
                "magnitude_type": "ML",
                "raw_index": 956,
                "raw": {"Referencia": "15.68 km al S de La Ligua"},
            }
        ],
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000957",
                "event_time": "2026-11-24 20:27:57",
                "latitude": -30.972,
                "longitude": -71.426,
                "depth_km": 49.7,
                "magnitude": 4.4,
                "magnitude_type": "MLv",
                "analyst": "tark",
                "raw_index": 957,
                "raw": {},
            }
        ],
    )

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Posible" in html
    assert "Fuera de 120 s / 50 km" in html
    assert "Ya atribuido a eventquery:000955" in html
    assert "fases mezcladas" not in html
    assert "Comparar" in html
    assert "<th>Fila</th>" not in html
    assert "Acciones" in html
    assert "sin-cruce-detalle" in html
    assert "Ver mapa comparativo" in html
    assert f"/jobs/{job.id}/indicios/sin-cruce/956/mapa.png" in html
    assert "volver_etiqueta=Volver+a+Sin+cruce" in html
    sin_cruce_html = html[html.index('id="sin-cruce-detalle"'):]
    assert "<th>Fuente</th>" in sin_cruce_html
    assert "SeisComp" in sin_cruce_html

    from app.blueprints import results as results_bp

    monkeypatch.setattr(
        results_bp,
        "mapa_comparacion_cruce",
        lambda *args, **kwargs: b"\x89PNG\r\n\x1a\n",
    )
    imagen = client.get(f"/jobs/{job.id}/indicios/sin-cruce/956/mapa.png")
    assert imagen.status_code == 200
    assert imagen.data.startswith(b"\x89PNG")
