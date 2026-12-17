"""Pruebas de estadísticas de solicitudes de revisión."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.extensions import db
from app.models import (
    Job,
    ReviewRequest,
    ReviewRequestEvent,
    User,
    UserRole,
    nuevo_uuid,
)
from app.services import review_stats


def _login(client, username: str, password: str = "secret"):
    client.post("/logout")
    return client.post(
        "/login",
        data={"username": username, "password": password},
    )


def _usuario(username: str, role: str, extra=()) -> User:
    usuario = User(username=username, role=role, active=True)
    usuario.set_password("secret")
    db.session.add(usuario)
    db.session.flush()
    for rol in extra:
        db.session.add(UserRole(user_id=usuario.id, role=rol))
    db.session.commit()
    return usuario


def _job() -> Job:
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 1, 1, tzinfo=UTC),
        period_end=datetime(2026, 1, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    return job


def _solicitud(
    job: Job,
    creador: User,
    asignado: User,
    *,
    estado: str = "cerrada",
    kind: str = "solucion",
    fuente: str = "seiscomp",
    notified_at=None,
    accepted_at=None,
    closed_at=None,
    evento=None,
) -> ReviewRequest:
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id=fuente,
        kind=kind,
        created_by_id=creador.id,
        assigned_to_id=asignado.id,
        status=estado,
        notified_at=notified_at or datetime(2026, 1, 1, 10, tzinfo=UTC),
        accepted_at=accepted_at,
        closed_at=closed_at,
        report_format="pdf",
        report_name="informe.pdf",
        report_path="revisiones/informe.pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    if evento is not None:
        db.session.add(
            ReviewRequestEvent(
                request_id=solicitud.id,
                source_id=fuente,
                event_id=evento.get("event_id", f"ev:{solicitud.id}"),
                source_event_id=evento.get("source_event_id", ""),
                fila_catalogo=evento.get("fila_catalogo"),
                event_time=evento.get("event_time", "2026-01-01 00:00:00"),
                motive=evento.get("motive", ""),
                priority=evento.get("priority", ""),
                parameters_changed=evento.get("parameters_changed", False),
                unpublished=evento.get("unpublished", False),
                updated_url=evento.get("updated_url"),
                observation=evento.get("observation"),
                fila=evento.get("fila"),
            )
        )
    db.session.commit()
    return solicitud


def _preparar_datos():
    job = _job()
    admin = User.query.filter_by(username="tester").one()
    supervisor = _usuario("supervisor-est", "supervisor")
    analista = _usuario("analista-est", "analista")
    otro = _usuario("otro-est", "analista")
    base = datetime(2026, 1, 1, 10, tzinfo=UTC)
    _solicitud(
        job,
        admin,
        supervisor,
        estado="cerrada",
        kind="publicacion",
        fuente="eventquery",
        notified_at=base,
        accepted_at=base + timedelta(hours=2),
        closed_at=base + timedelta(days=1),
        evento={
            "event_id": "eventquery:1",
            "motive": "publicacion",
            "priority": "Alta",
            "parameters_changed": True,
            "fila": {
                "motivo": "publicacion",
                "tipos_indicio": "origen_alternativo",
            },
        },
    )
    _solicitud(
        job,
        admin,
        analista,
        estado="cerrada",
        kind="solucion",
        fuente="seiscomp",
        notified_at=base + timedelta(days=1),
        accepted_at=base + timedelta(days=1, hours=1),
        closed_at=base + timedelta(days=1, hours=5),
        evento={
            "event_id": "seiscomp:2",
            "motive": "picks",
            "priority": "Media",
            "unpublished": True,
            "fila": {
                "motivo": "picks",
                "tipos_indicio": "picks_faltantes,residual_alto",
            },
        },
    )
    _solicitud(
        job,
        admin,
        supervisor,
        estado="notificada",
        kind="mixta",
        fuente="seiscomp",
        notified_at=base + timedelta(days=2),
        evento={
            "event_id": "seiscomp:3",
            "motive": "fase",
            "priority": "Informativa",
            "updated_url": "https://example.org/evento",
            "fila": {
                "motivo": "fase",
                "tipos_indicio": "residual_alto",
            },
        },
    )
    _solicitud(
        job,
        admin,
        otro,
        estado="borrador",
        kind="solucion",
        fuente="seiscomp",
        notified_at=base + timedelta(days=3),
        evento={
            "event_id": "seiscomp:4",
            "motive": "paneles",
            "fila": {"motivo": "paneles"},
        },
    )
    return job, supervisor, analista, otro


def test_estadisticas_calculan_resumen_tiempos_y_motivos(app):
    job, supervisor, analista, _otro = _preparar_datos()

    datos = review_stats.estadisticas()
    resumen = datos["resumen"]
    assert resumen["solicitudes"] == 4
    assert resumen["eventos"] == 4
    assert resumen["borradores"] == 1
    assert resumen["notificadas"] == 1
    assert resumen["en_proceso"] == 0
    assert resumen["cerradas"] == 2
    assert resumen["enviadas"] == 3
    assert resumen["aceptadas"] == 2
    assert resumen["tasa_aceptacion"] == 66.7
    assert resumen["tasa_cierre"] == 66.7

    aceptacion = datos["tiempos"]["aceptacion"]
    assert aceptacion["n"] == 2
    assert aceptacion["promedio"] == 5400
    assert aceptacion["mediana"] == 5400
    resolucion = datos["tiempos"]["resolucion"]
    assert resolucion["n"] == 2
    assert resolucion["promedio"] == 46800
    assert resolucion["mediana"] == 46800
    ciclo = datos["tiempos"]["ciclo"]
    assert ciclo["n"] == 2
    assert ciclo["promedio"] == 52200
    assert ciclo["mediana"] == 52200

    etiquetas_hist = [
        fila["etiqueta"]
        for fila in datos["histogramas"]["aceptacion"]
    ]
    assert etiquetas_hist == [
        "< 1 h",
        "1–4 h",
        "4–12 h",
        "12 h–1 d",
        "1–3 d",
        "> 3 d",
    ]
    aceptacion_hist = {
        fila["etiqueta"]: fila["cantidad"]
        for fila in datos["histogramas"]["aceptacion"]
    }
    assert aceptacion_hist["1–4 h"] == 2
    resolucion_hist = {
        fila["etiqueta"]: fila["cantidad"]
        for fila in datos["histogramas"]["resolucion"]
    }
    assert resolucion_hist["4–12 h"] == 1
    assert resolucion_hist["12 h–1 d"] == 1

    resultados = datos["resultados"]
    assert resultados["eventos_modificados"] == 2
    assert resultados["eventos_actualizados"] == 1
    assert resultados["eventos_despublicados"] == 1
    assert resultados["eventos_con_url"] == 1

    motivos = {fila["etiqueta"]: fila for fila in datos["por_motivo"]}
    assert motivos["Estaciones cercanas sin aportar"]["eventos"] == 1
    assert motivos["Revisión de publicación"]["eventos"] == 1
    assert motivos["Inconsistencia de fases"]["eventos"] == 1

    tipos = {fila["etiqueta"]: fila for fila in datos["por_kind"]}
    assert tipos["Solución local"]["solicitudes"] == 2
    assert tipos["Publicación"]["solicitudes"] == 1
    assert tipos["Mixta"]["solicitudes"] == 1

    analistas = {fila["analista"]: fila for fila in datos["por_analista"]}
    assert analistas["supervisor-est"]["solicitudes"] == 2
    assert analistas["analista-est"]["solicitudes"] == 1
    assert analistas["otro-est"]["solicitudes"] == 1

    indicadores = {
        fila["etiqueta"]: fila["eventos"]
        for fila in datos["por_indicador"]
    }
    assert indicadores["Solución alternativa con más datos"] == 1
    assert indicadores["Residual alto"] == 2


def test_estadisticas_filtran_por_fecha_fuente_tipo_estado_y_analista(app):
    _job, supervisor, analista, _otro = _preparar_datos()

    por_analista = review_stats.estadisticas(
        analista_id=analista.id
    )
    assert por_analista["resumen"]["solicitudes"] == 1
    assert por_analista["resumen"]["eventos"] == 1

    por_fuente = review_stats.estadisticas(fuente="eventquery")
    assert por_fuente["resumen"]["solicitudes"] == 1
    assert por_fuente["por_kind"][0]["etiqueta"] == "Publicación"

    por_tipo = review_stats.estadisticas(kind="mixta")
    assert por_tipo["resumen"]["solicitudes"] == 1
    assert por_tipo["resumen"]["notificadas"] == 1

    por_estado = review_stats.estadisticas(estado="cerrada")
    assert por_estado["resumen"]["solicitudes"] == 2
    assert por_estado["resumen"]["cerradas"] == 2

    por_fecha = review_stats.estadisticas(
        desde="2026-01-02",
        hasta="2026-01-02",
    )
    assert por_fecha["resumen"]["solicitudes"] == 1
    assert por_fecha["resumen"]["cerradas"] == 1

    invertido = review_stats.estadisticas(
        desde="2026-01-04",
        hasta="2026-01-02",
    )
    assert invertido["filtros"]["desde"] == "2026-01-02"
    assert invertido["filtros"]["hasta"] == "2026-01-04"
    assert invertido["resumen"]["solicitudes"] == 3


def test_estadisticas_visibilidad_para_usuario_no_global(app):
    job, supervisor, analista, _otro = _preparar_datos()
    creador = User.query.filter_by(username="tester").one()
    _solicitud(
        job,
        creador,
        supervisor,
        estado="cerrada",
        fuente="seiscomp",
        evento={"event_id": "seiscomp:externa", "motive": "fase"},
    )

    datos_analista = review_stats.estadisticas(usuario=analista)
    assert datos_analista["resumen"]["solicitudes"] == 1
    assert all(
        fila["analista"] == "analista-est"
        for fila in datos_analista["por_analista"]
    )

    datos_supervisor = review_stats.estadisticas(usuario=supervisor)
    assert datos_supervisor["resumen"]["solicitudes"] == 5


def test_estadisticas_formato_duracion():
    assert review_stats.formatear_duracion(None) == "—"
    assert review_stats.formatear_duracion(45) == "45 s"
    assert review_stats.formatear_duracion(120) == "2 min"
    assert review_stats.formatear_duracion(3660) == "1 h 1 min"
    assert review_stats.formatear_duracion(90000) == "1 d 1 h"


def test_ruta_estadisticas_solo_para_supervisores(client):
    _supervisor = _usuario("supervisor-ruta", "supervisor")
    _compuesto = _usuario(
        "compuesto-ruta",
        "supervisor",
        extra=("analista",),
    )
    _analista = _usuario("analista-ruta", "analista")

    _login(client, "supervisor-ruta")
    respuesta = client.get("/revisiones/estadisticas")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Estadísticas de revisión" in html
    assert "Tiempos de respuesta" in html
    assert "estadistica-vacia" in html
    assert "grafico-tendencia" not in html
    assert "grafico-motivos" not in html
    assert "grafico-aceptacion" not in html
    assert "grafico-resolucion" not in html
    assert "estadisticas-datos" in html
    assert "revisiones_estadisticas.js" in html
    assert "plotly.min.js" not in html
    index = client.get("/revisiones").get_data(as_text=True)
    assert "/revisiones/estadisticas" in index

    _login(client, "compuesto-ruta")
    assert client.get("/revisiones/estadisticas").status_code == 200

    _login(client, "analista-ruta")
    assert client.get("/revisiones/estadisticas").status_code == 403
    index = client.get("/revisiones").get_data(as_text=True)
    assert "/revisiones/estadisticas" not in index

    _login(client, "tester")
    assert client.get("/revisiones/estadisticas").status_code == 403
    index = client.get("/revisiones").get_data(as_text=True)
    assert "/revisiones/estadisticas" not in index


def test_ruta_estadisticas_aplica_filtros_y_motivos(client):
    _preparar_datos()
    _usuario("supervisor-filtro", "supervisor")
    _login(client, "supervisor-filtro")

    respuesta = client.get(
        "/revisiones/estadisticas",
        query_string={"fuente": "eventquery", "tipo": "publicacion"},
    )
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert "Revisión de publicación" in html
    assert "Publicación" in html
    assert "estadistica-distribucion" in html
    assert "estadistica-ranking" in html
    assert "estadistica-evolucion" in html

    vacia = client.get(
        "/revisiones/estadisticas",
        query_string={"fuente": "no-existe"},
    )
    assert vacia.status_code == 200
    assert "No hay solicitudes para los filtros seleccionados" in (
        vacia.get_data(as_text=True)
    )


def test_estadisticas_usa_graficos_con_datos_suficientes(client):
    job = _job()
    admin = User.query.filter_by(username="tester").one()
    _usuario("supervisor-graf", "supervisor")
    analista = _usuario("analista-graf", "analista")
    for indice in range(6):
        mes = indice % 3
        base = datetime(2026, 1 + mes, 1, 10, tzinfo=UTC)
        _solicitud(
            job,
            admin,
            analista,
            estado="cerrada",
            notified_at=base,
            accepted_at=base + timedelta(hours=1),
            closed_at=base + timedelta(hours=3),
            evento={
                "event_id": f"eventquery:{indice}",
                "motive": "fase",
                "priority": "Alta",
            },
        )
    _login(client, "supervisor-graf")

    html = client.get("/revisiones/estadisticas").get_data(as_text=True)

    assert 'id="grafico-tendencia"' in html
    assert 'id="grafico-aceptacion"' in html
    assert 'id="grafico-resolucion"' in html
    assert "grafico-motivos" not in html
    assert "grafico-analistas" not in html
    assert "plotly.min.js" in html
    assert "estadistica-ranking" in html
