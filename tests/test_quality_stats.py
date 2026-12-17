"""Pruebas del panel histórico de seguimiento de calidad."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.extensions import db
from app.models import (
    EventCase,
    EventCaseEpisode,
    EventCaseObservation,
    User,
)
from app.services import quality_stats


def _usuario(username: str, role: str) -> User:
    usuario = User(username=username, role=role, active=True)
    usuario.set_password("secret")
    db.session.add(usuario)
    db.session.commit()
    return usuario


def _login(client, username: str, password: str = "secret"):
    client.post("/logout")
    return client.post(
        "/login", data={"username": username, "password": password}
    )


def _preparar_datos():
    admin = _usuario("admin-seg", "admin")
    supervisor = _usuario("supervisor-seg", "supervisor")
    supervisor2 = _usuario("supervisor2-seg", "supervisor")
    analista = _usuario("analista-seg", "analista")
    base = datetime(2026, 1, 1, 10, tzinfo=UTC)

    caso_eventquery = EventCase(
        source_id="eventquery",
        local_source_id="seiscomp",
        local_source_event_id="csn_sc62026ybalw",
        fingerprint="a" * 64,
        event_time="2026-01-01 09:00:00",
        latitude=-18.0,
        longitude=-69.06,
        depth_km=85.0,
        magnitude=2.8,
        original_analyst="Jere",
        snapshot={
            "event_id": "eventquery:000293",
            "motive": "publicacion",
        },
        status="discrepancia",
    )
    caso_local = EventCase(
        source_id="seiscomp",
        local_source_id="seiscomp",
        local_source_event_id="csn_sc62026ydsja",
        fingerprint="b" * 64,
        event_time="2026-01-15 09:00:00",
        latitude=-20.8,
        longitude=-68.46,
        depth_km=33.0,
        magnitude=2.6,
        original_analyst="mary",
        snapshot={
            "event_id": "seiscomp:000853",
            "motive": "picks",
        },
        status="pendiente_verificacion",
    )
    db.session.add_all([caso_eventquery, caso_local])
    db.session.flush()

    solicitud_a1 = EventCaseEpisode(
        case_id=caso_eventquery.id,
        request_id=101,
        request_event_id=1001,
        job_id="job-a",
        source_id="eventquery",
        event_time="2026-01-01 09:00:00",
        latitude=-18.0,
        longitude=-69.06,
        depth_km=85.0,
        magnitude=2.8,
        analyst="Jere",
        created_by_id=supervisor.id,
        created_by_username="supervisor-seg",
        assigned_to_id=analista.id,
        assigned_to_username="analista-seg",
        request_status="cerrada",
        episode_status="confirmado",
        reported_outcome="actualizado",
        reported_parameters_changed=True,
        reported_unpublished=False,
        snapshot={
            "event_id": "eventquery:000293",
            "motive": "publicacion",
        },
        opened_at=base,
        notified_at=base + timedelta(hours=1),
        closed_at=base + timedelta(days=1),
    )
    solicitud_a2 = EventCaseEpisode(
        case_id=caso_eventquery.id,
        request_id=102,
        request_event_id=1002,
        job_id="job-b",
        source_id="eventquery",
        event_time="2026-01-01 09:00:00",
        latitude=-18.0,
        longitude=-69.06,
        depth_km=85.0,
        magnitude=2.8,
        analyst="Jere",
        created_by_id=supervisor2.id,
        created_by_username="supervisor2-seg",
        assigned_to_id=analista.id,
        assigned_to_username="analista-seg",
        request_status="cerrada",
        episode_status="discrepancia",
        reported_outcome="actualizado",
        reported_parameters_changed=True,
        reported_unpublished=False,
        snapshot={
            "event_id": "eventquery:000293",
            "motive": "publicacion",
        },
        opened_at=base + timedelta(days=31),
        notified_at=base + timedelta(days=31, hours=1),
        closed_at=base + timedelta(days=32),
    )
    solicitud_b = EventCaseEpisode(
        case_id=caso_local.id,
        request_id=103,
        request_event_id=1003,
        job_id="job-c",
        source_id="seiscomp",
        event_time="2026-01-15 09:00:00",
        latitude=-20.8,
        longitude=-68.46,
        depth_km=33.0,
        magnitude=2.6,
        analyst="mary",
        created_by_id=supervisor.id,
        created_by_username="supervisor-seg",
        assigned_to_id=analista.id,
        assigned_to_username="analista-seg",
        request_status="cerrada",
        episode_status="pendiente_verificacion",
        reported_outcome="actualizado",
        reported_parameters_changed=True,
        reported_unpublished=False,
        snapshot={
            "event_id": "seiscomp:000853",
            "motive": "picks",
        },
        opened_at=base + timedelta(days=14),
        notified_at=base + timedelta(days=14, hours=1),
        closed_at=base + timedelta(days=15),
    )
    db.session.add_all([solicitud_a1, solicitud_a2, solicitud_b])
    db.session.flush()

    observacion_1 = EventCaseObservation(
        case_id=caso_eventquery.id,
        episode_id=solicitud_a1.id,
        job_id="job-nuevo-a",
        verification_job_created_at=base + timedelta(days=3),
        matched_method="local_source_event_id",
        observed_status="actualizado",
        verification_status="confirmado",
        before_snapshot={},
        observed_snapshot={},
        changes={"depth_km": {"antes": 85.0, "despues": 95.2}},
        evidence={},
        observed_at=base + timedelta(days=3),
    )
    observacion_2 = EventCaseObservation(
        case_id=caso_eventquery.id,
        episode_id=solicitud_a2.id,
        job_id="job-nuevo-b",
        verification_job_created_at=base + timedelta(days=35),
        matched_method="local_source_event_id",
        observed_status="sin_cambios",
        verification_status="discrepancia",
        before_snapshot={},
        observed_snapshot={},
        changes={},
        evidence={},
        observed_at=base + timedelta(days=35),
    )
    db.session.add_all([observacion_1, observacion_2])
    db.session.commit()
    return {
        "admin": admin,
        "supervisor": supervisor,
        "analista": analista,
        "caso_eventquery": caso_eventquery,
        "caso_local": caso_local,
    }


def test_estadisticas_calcula_resumen_tiempos_y_reincidencia(app):
    _preparar_datos()

    datos = quality_stats.estadisticas()
    resumen = datos["resumen"]
    assert resumen["casos"] == 2
    assert resumen["episodios"] == 3
    assert resumen["casos_reincidentes"] == 1
    assert resumen["confirmados"] == 1
    assert resumen["discrepancias"] == 1
    assert resumen["pendientes"] == 1
    assert resumen["observaciones"] == 2
    assert resumen["tasa_confirmacion"] == 50.0
    assert resumen["tasa_discrepancia"] == 50.0

    tiempos = datos["tiempos"]["verificacion"]
    assert tiempos["n"] == 2
    assert tiempos["promedio"] == 216000.0
    assert tiempos["mediana"] == 216000.0
    assert round(tiempos["p90"], 1) == 250560.0
    assert len(datos["histogramas"]["verificacion"]) == 6
    assert sum(
        fila["cantidad"]
        for fila in datos["histogramas"]["verificacion"]
    ) == 2

    observados = {
        fila["clave"]: fila["cantidad"]
        for fila in datos["por_observado"]
    }
    assert observados["actualizado"] == 1
    assert observados["sin_cambios"] == 1

    verificaciones = {
        fila["clave"]: fila["cantidad"]
        for fila in datos["por_verificacion"]
    }
    assert verificaciones["confirmado"] == 1
    assert verificaciones["discrepancia"] == 1

    analistas = {fila["etiqueta"]: fila for fila in datos["por_analista"]}
    assert analistas["Jere"]["episodios"] == 2
    assert analistas["Jere"]["casos_reincidentes"] == 1
    assert analistas["Jere"]["tasa_confirmacion"] == 50.0
    assert analistas["mary"]["pendientes"] == 1

    motivos = {fila["etiqueta"]: fila for fila in datos["por_motivo"]}
    assert motivos["Revisión de publicación"]["episodios"] == 2
    assert motivos["Revisión de publicación"]["casos_reincidentes"] == 1
    assert motivos["Estaciones cercanas sin aportar"]["episodios"] == 1

    fuentes = {fila["etiqueta"]: fila for fila in datos["por_fuente"]}
    assert fuentes["Eventquery"]["episodios"] == 2
    assert fuentes["SeisComp"]["episodios"] == 1

    revisores = {fila["etiqueta"]: fila for fila in datos["por_revisor"]}
    assert revisores["supervisor-seg"]["episodios"] == 2
    assert revisores["supervisor2-seg"]["episodios"] == 1

    reincidentes = datos["reincidentes"]
    assert len(reincidentes) == 1
    assert reincidentes[0]["evento"] == "eventquery:000293"
    assert reincidentes[0]["episodios"] == 2
    assert reincidentes[0]["solicitudes"] == [101, 102]

    tendencia = {fila["periodo"]: fila for fila in datos["tendencia"]}
    assert tendencia["2026-01"]["episodios"] == 2
    assert tendencia["2026-01"]["confirmados"] == 1
    assert tendencia["2026-02"]["discrepancias"] == 1


def test_estadisticas_filtran_por_fuente_analista_revisor_y_estado(app):
    _preparar_datos()

    por_fuente = quality_stats.estadisticas(fuente="seiscomp")
    assert por_fuente["resumen"]["episodios"] == 1
    assert por_fuente["resumen"]["pendientes"] == 1

    por_analista = quality_stats.estadisticas(analista="Jere")
    assert por_analista["resumen"]["episodios"] == 2
    assert por_analista["resumen"]["casos_reincidentes"] == 1

    por_revisor = quality_stats.estadisticas(revisor="supervisor2-seg")
    assert por_revisor["resumen"]["episodios"] == 1
    assert por_revisor["resumen"]["discrepancias"] == 1

    por_estado = quality_stats.estadisticas(estado="confirmado")
    assert por_estado["resumen"]["episodios"] == 1
    assert por_estado["resumen"]["confirmados"] == 1

    opciones = quality_stats.opciones_filtros()
    assert {item["id"] for item in opciones["fuentes"]} == {
        "eventquery",
        "seiscomp",
    }
    assert {item["id"] for item in opciones["analistas"]} == {
        "Jere",
        "mary",
    }


def test_ruta_seguimiento_usa_graficos_con_datos_suficientes(
    app, client, monkeypatch
):
    _preparar_datos()
    datos = quality_stats.estadisticas()
    datos["tiempos"] = {
        "verificacion": {
            "n": 6,
            "promedio": 3600.0,
            "mediana": 3600.0,
            "p90": 7200.0,
        }
    }
    datos["tendencia"] = [
        {
            "periodo": "2026-03",
            "episodios": 2,
            "confirmados": 1,
            "discrepancias": 1,
            "pendientes": 0,
        },
        {
            "periodo": "2026-02",
            "episodios": 2,
            "confirmados": 1,
            "discrepancias": 0,
            "pendientes": 1,
        },
        {
            "periodo": "2026-01",
            "episodios": 2,
            "confirmados": 1,
            "discrepancias": 0,
            "pendientes": 1,
        },
    ]
    monkeypatch.setattr(
        "app.blueprints.revisiones.quality_stats.estadisticas",
        lambda **_kwargs: datos,
    )
    _login(client, "supervisor-seg")

    html = client.get("/revisiones/seguimiento").get_data(as_text=True)

    assert 'id="grafico-tendencia-calidad"' in html
    assert 'id="grafico-verificacion"' in html
    assert "plotly.min.js" in html
    assert "revisiones_estadisticas.js" in html
    assert "estadistica-evolucion" not in html


def test_ruta_seguimiento_solo_supervisores(app, client):
    _preparar_datos()

    _login(client, "supervisor-seg")
    respuesta = client.get("/revisiones/seguimiento")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Seguimiento de calidad" in html
    assert "Tasa confirmación" in html
    assert "Casos reincidentes" in html
    assert "¿Qué significan estos indicadores?" in html
    assert "Reincidencia" in html
    assert "eventquery:000293" in html
    assert "estadistica-distribucion" in html
    assert "estadistica-evolucion" in html
    assert "estadistica-tiempo-resumen" in html
    assert "calidad-estadisticas-datos" in html
    assert "revisiones_estadisticas.js" in html
    assert "grafico-tendencia-calidad" not in html
    assert "grafico-verificacion" not in html
    assert "plotly.min.js" not in html
    indice = client.get("/revisiones").get_data(as_text=True)
    assert "/revisiones/seguimiento" in indice

    _login(client, "admin-seg")
    assert client.get("/revisiones/seguimiento").status_code == 403
    indice = client.get("/revisiones").get_data(as_text=True)
    assert "/revisiones/seguimiento" not in indice

    _login(client, "analista-seg")
    assert client.get("/revisiones/seguimiento").status_code == 403
    indice = client.get("/revisiones").get_data(as_text=True)
    assert "/revisiones/seguimiento" not in indice
