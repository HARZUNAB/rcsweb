"""Pruebas del seguimiento de calidad: casos y episodios."""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import (
    EventCase,
    EventCaseEpisode,
    EventCaseObservation,
    Job,
    JobSource,
    ReviewRequest,
    ReviewRequestEvent,
    User,
    UserRole,
    nuevo_uuid,
    utcnow,
)
from app.services import indicios, pipeline, quality_tracking
from app.services.workspace import crear_workspace


def _trabajo(
    admin: User,
    *,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    created_at: datetime | None = None,
    fuentes: tuple[str, ...] = (),
) -> Job:
    job = Job(
        id=nuevo_uuid(),
        status="done",
        period_start=period_start
        or datetime(2026, 12, 1, tzinfo=UTC),
        period_end=period_end
        or datetime(2026, 12, 15, 23, 59, 59, tzinfo=UTC),
        created_at=created_at or utcnow(),
        created_by_id=admin.id,
    )
    db.session.add(job)
    db.session.flush()
    for kind in fuentes:
        db.session.add(
            JobSource(
                job_id=job.id,
                kind=kind,
                alias=kind,
                format=(
                    "referencia" if kind == "eventquery" else "local_export"
                ),
                role=(
                    "referencia"
                    if kind == "eventquery"
                    else "local_principal"
                ),
                status="ok",
            )
        )
    db.session.commit()
    crear_workspace(job.id)
    return job


def _evento_seiscomp(
    *,
    event_id: str = "seiscomp:000718",
    source_event_id: str = "csn_sc62026ybalw",
    event_time: str = "2026-12-09 00:27:48",
    latitude: float = -17.996,
    longitude: float = -69.064,
    depth_km: float = 85.0,
    magnitude: float = 2.8,
    origin_id: str = "NLL.old",
) -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": event_id,
        "source_event_id": source_event_id,
        "event_time": event_time,
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth_km,
        "magnitude": magnitude,
        "magnitude_type": "MLv",
        "analyst": "Jere",
        "origin_id": origin_id,
        "raw_index": 718,
        "raw": {},
    }


def _local_seiscomp(job: Job, evento: dict | None = None) -> None:
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [evento or _evento_seiscomp()],
    )


def _calidad(
    job: Job,
    local_source: str,
    *,
    local_sid: str,
    event_id: str,
    cruce: str,
) -> None:
    ruta = indicios.ruta_calidad(
        crear_workspace(job.id), local_source
    )
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fila = {campo: "" for campo in indicios.CAMPOS_EVENTO}
    fila.update(
        {
            "evento": event_id,
            "id_evento_fuente": local_sid,
            "cruce_eventquery": cruce,
        }
    )
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(
            archivo, fieldnames=indicios.CAMPOS_EVENTO
        )
        escritor.writeheader()
        escritor.writerow(fila)


def _analista(username: str = "gjerez") -> User:
    usuario = User(
        username=username,
        role="analista",
        analyst_code=username[:12],
        email=f"{username}@example.org",
    )
    usuario.set_password("secret")
    db.session.add(usuario)
    db.session.commit()
    return usuario


def _solicitud(
    job: Job,
    admin: User,
    asignado: User,
    eventos: list[dict],
    *,
    status: str = "borrador",
    closing_note: str | None = None,
    closed_at: datetime | None = None,
    created_at: datetime | None = None,
) -> ReviewRequest:
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id=eventos[0].get("source_id", "eventquery"),
        created_by_id=admin.id,
        assigned_to_id=asignado.id,
        status=status,
        kind="solucion",
        notified_at=utcnow(),
        closed_at=closed_at,
        closing_note=closing_note,
        created_at=created_at or utcnow(),
        report_format="pdf",
        email_skipped=True,
    )
    db.session.add(solicitud)
    db.session.flush()
    for datos in eventos:
        fila = datos.get("fila") or {}
        db.session.add(
            ReviewRequestEvent(
                request_id=solicitud.id,
                source_id=datos.get("source_id", "eventquery"),
                event_id=datos["event_id"],
                source_event_id=datos.get("source_event_id", ""),
                fila_catalogo=datos.get("fila_catalogo"),
                event_time=datos.get("event_time", ""),
                latitude=datos.get("latitude"),
                longitude=datos.get("longitude"),
                depth_km=datos.get("depth_km"),
                magnitude=datos.get("magnitude"),
                magnitude_type=datos.get("magnitude_type", ""),
                analyst=datos.get("analyst", ""),
                parameters_changed=datos.get("parameters_changed", False),
                unpublished=datos.get("unpublished", False),
                updated_url=datos.get("updated_url"),
                observation=datos.get("observation"),
                fila=fila,
            )
        )
    db.session.commit()
    return solicitud


def _evento_publicacion(
    *,
    event_id: str = "eventquery:000293",
    con_candidato: bool = True,
    event_time: str = "2026-12-09 00:27:48",
    latitude: float = -18.0,
    longitude: float = -69.06,
    depth_km: float = 85.0,
    magnitude: float = 2.8,
    local_event_id: str = "seiscomp:000718",
) -> dict:
    fila = {
        "fuente": "eventquery",
        "evento": event_id,
        "fecha_hora": event_time,
        "latitud": latitude,
        "longitud": longitude,
        "profundidad_km": depth_km,
        "magnitud": magnitude,
        "magnitud_tipo": "MLv",
        "analista": "Jere",
    }
    if con_candidato:
        fila["cruce"] = {
            "candidato": {
                "fuente": "seiscomp",
                "evento_local": local_event_id,
                "analista": "Jere",
            }
        }
    return {
        "source_id": "eventquery",
        "event_id": event_id,
        "fila_catalogo": 293,
        "event_time": event_time,
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth_km,
        "magnitude": magnitude,
        "magnitude_type": "MLv",
        "analyst": "Jere",
        "fila": fila,
    }


def test_crea_caso_con_identidad_local_desde_publicacion(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    job = _trabajo(admin)
    _local_seiscomp(job)
    solicitud = _solicitud(
        job, admin, asignado, [_evento_publicacion()]
    )

    resultado = quality_tracking.registrar_episodio_solicitud(solicitud)
    assert resultado == {"creados": 1, "actualizados": 0}

    caso = db.session.execute(db.select(EventCase)).scalar_one()
    episodio = db.session.execute(
        db.select(EventCaseEpisode)
    ).scalar_one()
    assert caso.source_id == "eventquery"
    assert caso.local_source_id == "seiscomp"
    assert caso.local_source_event_id == "csn_sc62026ybalw"
    assert caso.event_time == "2026-12-09 00:27:48"
    assert caso.latitude == -18.0
    assert caso.longitude == -69.06
    assert caso.original_analyst == "Jere"
    assert len(caso.fingerprint or "") == 64
    assert caso.status == "abierto"
    assert episodio.case_id == caso.id
    assert episodio.request_id == solicitud.id
    assert episodio.created_by_username == "tester"
    assert episodio.assigned_to_username == "gjerez"
    assert episodio.request_status == "borrador"
    assert episodio.episode_status == "abierto"
    assert episodio.snapshot["event_id"] == "eventquery:000293"
    assert episodio.snapshot["cruce"]["candidato"]["evento_local"] == (
        "seiscomp:000718"
    )

    resultado = quality_tracking.registrar_episodio_solicitud(solicitud)
    assert resultado == {"creados": 0, "actualizados": 1}
    assert len(db.session.execute(db.select(EventCase)).scalars().all()) == 1
    assert (
        len(db.session.execute(db.select(EventCaseEpisode)).scalars().all())
        == 1
    )


def test_actualiza_respuesta_al_cerrar_solicitud(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    job = _trabajo(admin)
    _local_seiscomp(job)
    solicitud = _solicitud(
        job, admin, asignado, [_evento_publicacion()]
    )
    quality_tracking.registrar_episodio_solicitud(solicitud)

    evento = solicitud.events[0]
    evento.parameters_changed = False
    evento.unpublished = False
    evento.observation = "Evento reprocesado y actualizado en publica"
    solicitud.status = "cerrada"
    solicitud.closed_at = utcnow()
    solicitud.closing_note = "Actualizado en publica"
    db.session.commit()

    resultado = quality_tracking.actualizar_respuesta_solicitud(solicitud)
    assert resultado == {"actualizados": 1}
    db.session.expire_all()
    episodio = db.session.execute(
        db.select(EventCaseEpisode)
    ).scalar_one()
    caso = db.session.execute(db.select(EventCase)).scalar_one()
    assert episodio.request_status == "cerrada"
    assert episodio.episode_status == "pendiente_verificacion"
    assert episodio.reported_outcome == "actualizado"
    assert episodio.reported_observation == (
        "Evento reprocesado y actualizado en publica"
    )
    assert episodio.request_closing_note == "Actualizado en publica"
    assert episodio.closed_at is not None
    assert caso.status == "pendiente_verificacion"


def test_infiere_resultado_informado_desde_campos_y_observacion():
    def evento(**datos):
        base = {
            "parameters_changed": False,
            "unpublished": False,
            "observation": "",
        }
        base.update(datos)
        return SimpleNamespace(**base)

    assert (
        quality_tracking._inferir_resultado_informado(
            evento(unpublished=True)
        )
        == "despublicado"
    )
    assert (
        quality_tracking._inferir_resultado_informado(
            evento(parameters_changed=True)
        )
        == "actualizado"
    )
    assert (
        quality_tracking._inferir_resultado_informado(
            evento(observation="Evento despublicado en Publica")
        )
        == "despublicado"
    )
    assert (
        quality_tracking._inferir_resultado_informado(
            evento(observation="Sin cambios en el catálogo")
        )
        == "sin_cambios"
    )
    assert (
        quality_tracking._inferir_resultado_informado(
            evento(observation="Revisado por el analista")
        )
        == "otro"
    )


def test_evento_local_y_fallback_publicado_sin_contraparte(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    job = _trabajo(admin)
    local = _solicitud(
        job,
        admin,
        asignado,
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000718",
                "source_event_id": "csn_sc62026ybalw",
                "fila_catalogo": 718,
                "event_time": "2026-12-09 00:27:48",
                "latitude": -17.996,
                "longitude": -69.064,
                "depth_km": 85.0,
                "magnitude": 2.8,
                "magnitude_type": "MLv",
                "analyst": "Jere",
                "fila": {},
            }
        ],
    )
    quality_tracking.registrar_episodio_solicitud(local)
    caso_local = db.session.execute(
        db.select(EventCase).where(
            EventCase.source_id == "seiscomp"
        )
    ).scalar_one()
    assert caso_local.local_source_id == "seiscomp"
    assert caso_local.local_source_event_id == "csn_sc62026ybalw"

    publicado = _evento_publicacion(
        event_id="eventquery:000453", con_candidato=False
    )
    sin_local = _solicitud(job, admin, asignado, [publicado])
    quality_tracking.registrar_episodio_solicitud(sin_local)
    caso_publicado = db.session.execute(
        db.select(EventCase).where(
            EventCase.source_id == "eventquery"
        )
    ).scalar_one()
    assert caso_publicado.local_source_id is None
    assert caso_publicado.local_source_event_id is None
    assert caso_publicado.fingerprint

    reintento = _evento_publicacion(
        event_id="eventquery:000500", con_candidato=False
    )
    segunda = _solicitud(job, admin, asignado, [reintento])
    resultado = quality_tracking.registrar_episodio_solicitud(segunda)
    assert resultado == {"creados": 1, "actualizados": 0}
    casos_publicados = (
        db.session.execute(
            db.select(EventCase).where(
                EventCase.source_id == "eventquery"
            )
        )
        .scalars()
        .all()
    )
    assert len(casos_publicados) == 1
    episodios = (
        db.session.execute(
            db.select(EventCaseEpisode).where(
                EventCaseEpisode.case_id == caso_publicado.id
            )
        )
        .scalars()
        .all()
    )
    assert len(episodios) == 2


def test_backfill_historico_y_cli(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    job = _trabajo(admin)
    _local_seiscomp(job)
    _solicitud(job, admin, asignado, [_evento_publicacion()])
    _solicitud(
        job,
        admin,
        asignado,
        [
            {
                **_evento_publicacion(
                    event_id="eventquery:000352",
                    con_candidato=False,
                    event_time="2026-12-10 11:46:25",
                    latitude=-20.81,
                    longitude=-68.46,
                ),
                "observation": "Evento reprocesado y despublicado en publica",
            }
        ],
        status="cerrada",
        closing_note="Despublicado",
        closed_at=utcnow(),
    )

    runner = app.test_cli_runner()
    resultado = runner.invoke(args=["backfill-quality-cases"])
    assert resultado.exit_code == 0, resultado.output
    assert "2 solicitudes procesadas" in resultado.output
    assert "2 episodios creados" in resultado.output
    assert (
        len(db.session.execute(db.select(EventCase)).scalars().all()) == 2
    )
    assert (
        len(
            db.session.execute(
                db.select(EventCaseEpisode)
            )
            .scalars()
            .all()
        )
        == 2
    )

    segunda = quality_tracking.backfill_casos()
    assert segunda["creados"] == 0
    assert segunda["actualizados"] == 2
    assert (
        len(
            db.session.execute(
                db.select(EventCaseEpisode)
            )
            .scalars()
            .all()
        )
        == 2
    )

    filtrado = quality_tracking.backfill_casos(job_id=nuevo_uuid())
    assert filtrado == {
        "solicitudes": 0,
        "creados": 0,
        "actualizados": 0,
    }


def _escenario_publicacion_actualizada(admin: User, asignado: User):
    old_job = _trabajo(
        admin,
        created_at=datetime(2026, 12, 15, 16, 11, tzinfo=UTC),
        fuentes=("eventquery", "seiscomp"),
    )
    _local_seiscomp(old_job)
    evento = _evento_publicacion()
    evento["observation"] = "Evento reprocesado y actualizado en publica"
    solicitud = _solicitud(
        old_job,
        admin,
        asignado,
        [evento],
        status="cerrada",
        closing_note="Actualizado en publica",
        closed_at=datetime(2026, 12, 15, 21, 42, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 19, 59, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(solicitud)

    new_job = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 16, 16, 49, tzinfo=UTC),
        fuentes=("eventquery", "seiscomp"),
    )
    _local_seiscomp(
        new_job,
        _evento_seiscomp(
            event_time="2026-12-09 00:27:54",
            latitude=-18.272,
            longitude=-69.176,
            depth_km=95.2,
            magnitude=2.6,
            origin_id="NLL.new",
        ),
    )
    _calidad(
        new_job,
        "seiscomp",
        local_sid="csn_sc62026ybalw",
        event_id="seiscomp:000718",
        cruce="con_cruce",
    )
    return solicitud, new_job


def test_verifica_publicacion_actualizada_y_confirma(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    solicitud, new_job = _escenario_publicacion_actualizada(
        admin, asignado
    )

    resultado = quality_tracking.verificar_casos_trabajo(new_job.id)
    assert resultado == {
        "episodios": 1,
        "observaciones": 1,
        "creadas": 1,
        "actualizadas": 0,
        "confirmados": 1,
        "discrepancias": 0,
        "pendientes": 0,
    }
    observacion = db.session.execute(
        db.select(EventCaseObservation)
    ).scalar_one()
    episodio = db.session.execute(
        db.select(EventCaseEpisode)
    ).scalar_one()
    caso = db.session.execute(db.select(EventCase)).scalar_one()
    assert observacion.episode_id == episodio.id
    assert observacion.job_id == new_job.id
    assert observacion.matched_method == "local_source_event_id"
    assert observacion.observed_status == "actualizado"
    assert observacion.verification_status == "confirmado"
    assert observacion.observed_snapshot["origin_id"] == "NLL.new"
    assert observacion.observed_snapshot["latitude"] == -18.272
    assert "event_time" in observacion.changes
    assert "depth_km" in observacion.changes
    assert "magnitude" in observacion.changes
    assert "latitude" in observacion.changes
    assert observacion.evidence["local_source_event_id"] == (
        "csn_sc62026ybalw"
    )
    assert observacion.evidence["publication_cruce"] is True
    assert episodio.episode_status == "confirmado"
    assert caso.status == "confirmado"
    assert solicitud.id == episodio.request_id

    repetido = quality_tracking.verificar_casos_trabajo(new_job.id)
    assert repetido["observaciones"] == 0
    assert (
        len(
            db.session.execute(
                db.select(EventCaseObservation)
            )
            .scalars()
            .all()
        )
        == 1
    )


def test_verifica_despublicacion_confirmada(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    old_job = _trabajo(
        admin,
        created_at=datetime(2026, 12, 15, 16, 11, tzinfo=UTC),
        fuentes=("eventquery", "seiscomp"),
    )
    _local_seiscomp(
        old_job,
        _evento_seiscomp(
            event_id="seiscomp:001083",
            source_event_id="csn_sc62026yiolh",
            event_time="2026-12-13 03:28:06",
            latitude=-33.58,
            longitude=-69.362,
            depth_km=33.5,
            magnitude=2.7,
        ),
    )
    evento = _evento_publicacion(
        event_id="eventquery:000453",
        event_time="2026-12-13 03:28:06",
        latitude=-33.58,
        longitude=-69.36,
        depth_km=33.5,
        magnitude=2.7,
        local_event_id="seiscomp:001083",
    )
    evento["observation"] = (
        "Reprocesado y despublicado en publica debido a localización "
        "fuera del territorio nacional"
    )
    solicitud = _solicitud(
        old_job,
        admin,
        asignado,
        [evento],
        status="cerrada",
        closing_note="Despublicado",
        closed_at=datetime(2026, 12, 15, 21, 42, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 19, 59, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(solicitud)

    new_job = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 16, 16, 49, tzinfo=UTC),
        fuentes=("eventquery", "seiscomp"),
    )
    _local_seiscomp(
        new_job,
        _evento_seiscomp(
            event_id="seiscomp:001083",
            source_event_id="csn_sc62026yiolh",
            event_time="2026-12-13 03:27:57",
            latitude=-33.576,
            longitude=-68.63,
            depth_km=9.6,
            magnitude=3.1,
        ),
    )
    _calidad(
        new_job,
        "seiscomp",
        local_sid="csn_sc62026yiolh",
        event_id="seiscomp:001083",
        cruce="sin_cruce",
    )

    resultado = quality_tracking.verificar_casos_trabajo(new_job.id)
    assert resultado["confirmados"] == 1
    observacion = db.session.execute(
        db.select(EventCaseObservation)
    ).scalar_one()
    assert observacion.observed_status == "despublicado"
    assert observacion.verification_status == "confirmado"
    assert observacion.evidence["publication_cruce"] is False
    assert "longitude" in observacion.changes
    assert (
        db.session.execute(db.select(EventCase)).scalar_one().status
        == "confirmado"
    )


def test_verifica_discrepancia_y_respeta_cierre_posterior(app):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    old_job = _trabajo(
        admin,
        created_at=datetime(2026, 12, 15, 16, 11, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(old_job)
    solicitud = _solicitud(
        old_job,
        admin,
        asignado,
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000718",
                "source_event_id": "csn_sc62026ybalw",
                "event_time": "2026-12-09 00:27:48",
                "latitude": -17.996,
                "longitude": -69.064,
                "depth_km": 85.0,
                "magnitude": 2.8,
                "magnitude_type": "MLv",
                "analyst": "Jere",
                "observation": "Evento actualizado en el catálogo local",
                "fila": {},
            }
        ],
        status="cerrada",
        closing_note="Actualizado",
        closed_at=datetime(2026, 12, 15, 21, 42, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 19, 59, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(solicitud)
    new_job = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 16, 16, 49, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(new_job)

    resultado = quality_tracking.verificar_casos_trabajo(new_job.id)
    assert resultado["discrepancias"] == 1
    observacion = db.session.execute(
        db.select(EventCaseObservation)
    ).scalar_one()
    assert observacion.observed_status == "sin_cambios"
    assert observacion.verification_status == "discrepancia"
    assert observacion.changes == {}
    assert (
        db.session.execute(db.select(EventCase)).scalar_one().status
        == "discrepancia"
    )

    # Un trabajo anterior al cierre de la solicitud no verifica el episodio.
    antiguo = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(antiguo)
    resultado_antiguo = quality_tracking.verificar_casos_trabajo(
        antiguo.id
    )
    assert resultado_antiguo["observaciones"] == 0


def test_pipeline_terminado_dispara_verificacion(app, monkeypatch):
    admin = User.query.filter_by(username="tester").one()
    job = _trabajo(admin)
    job.status = "running"
    db.session.commit()
    llamados = []
    monkeypatch.setattr(
        quality_tracking,
        "verificar_casos_trabajo",
        lambda job_id: llamados.append(job_id),
    )

    pipeline._terminar(job, "done")

    assert llamados == [job.id]


def test_trabajo_pagina_y_filtra_solicitudes_relacionadas(app, client):
    admin = User.query.filter_by(username="tester").one()
    supervisor = User(
        username="supervisor",
        role="supervisor",
        analyst_code="sup",
        email="supervisor@example.org",
    )
    supervisor.set_password("secret")
    db.session.add(supervisor)
    db.session.commit()
    job = _trabajo(
        admin,
        period_start=datetime(2026, 1, 1, tzinfo=UTC),
        period_end=datetime(2026, 1, 2, tzinfo=UTC),
        fuentes=("eventquery", "seiscomp"),
    )
    base = datetime(2026, 1, 1, 10, tzinfo=UTC)
    for i in range(55):
        fuente = "eventquery" if i % 2 == 0 else "seiscomp"
        analista = "Jere" if i % 2 == 0 else "mary"
        if i >= 45:
            verificacion = "discrepancia"
        elif i >= 37:
            verificacion = "pendiente"
        elif i < 5:
            verificacion = "ambiguo"
        else:
            verificacion = "confirmado"
        caso = EventCase(
            source_id=fuente,
            local_source_id="seiscomp",
            local_source_event_id=f"csn_{i}",
            fingerprint=f"{i:064d}",
            event_time="2026-01-01 09:00:00",
            original_analyst=analista,
            snapshot={
                "event_id": f"eventquery:{i:06d}",
                "motive": "publicacion",
            },
            status="pendiente_verificacion",
        )
        episodio = EventCaseEpisode(
            case=caso,
            request_id=1000 + i,
            request_event_id=2000 + i,
            job_id=job.id,
            source_id=fuente,
            event_time="2026-01-01 09:00:00",
            analyst=analista,
            created_by_username="supervisor",
            assigned_to_username="gjerez",
            request_status="cerrada",
            episode_status="pendiente_verificacion",
            snapshot={
                "event_id": f"eventquery:{i:06d}",
                "motive": "publicacion",
            },
            opened_at=base + timedelta(minutes=i),
            closed_at=base + timedelta(minutes=i, hours=1),
        )
        observacion = EventCaseObservation(
            case=caso,
            episode=episodio,
            job_id=job.id,
            verification_job_created_at=base + timedelta(days=1),
            matched_method="local_source_event_id",
            observed_status=(
                "actualizado"
                if verificacion == "confirmado"
                else "sin_cambios"
            ),
            verification_status=verificacion,
            before_snapshot={},
            observed_snapshot={},
            changes={},
            evidence={},
            observed_at=base + timedelta(minutes=i),
        )
        db.session.add_all([caso, episodio, observacion])
    db.session.commit()

    listado = quality_tracking.listar_observaciones_trabajo(
        job.id, page=1, per_page=10
    )
    assert listado["total"] == 55
    assert len(listado["items"]) == 10
    assert all(
        item.verification_status == "discrepancia"
        for item in listado["items"]
    )
    assert listado["resumen"]["discrepancia"] == 10
    assert listado["resumen"]["pendiente"] == 8

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "supervisor", "password": "secret"},
    )
    detalle = client.get(f"/jobs/{job.id}")
    assert detalle.status_code == 200
    html = detalle.get_data(as_text=True)
    assert "Trazabilidad de revisiones anteriores" in html
    assert "Ver todos los eventos y filtros" in html
    assert f"/jobs/{job.id}/seguimiento" in html
    assert "Total: 55" in html
    assert "Discrepancias: 10" in html
    assert "Pendientes de comprobación: 8" in html
    assert "Verificado en este trabajo: 55" in html
    assert "Verificación previa en otro trabajo: 0" in html
    assert "¿Qué significa el seguimiento de calidad?" in html
    assert "Verificación" in html
    assert "Ver discrepancias (10)" in html
    assert "Ver pendientes (8)" in html
    assert f"/jobs/{job.id}/seguimiento?estado=discrepancia" in html
    assert f"/jobs/{job.id}/seguimiento?estado=pendiente" in html
    assert "#1054" not in html
    assert "pidió revisar este evento" not in html
    assert "Respuesta del analista" not in html
    assert "Ver historia entre trabajos" not in html
    assert "#1005" not in html
    assert "Se muestran los primeros" not in html

    pagina1 = client.get(f"/jobs/{job.id}/seguimiento")
    assert pagina1.status_code == 200
    html1 = pagina1.get_data(as_text=True)
    assert "55 eventos" in html1
    assert "¿Qué significan estos resultados?" in html1
    assert "Cómo leer esta información" in html1
    assert "Resultado informado" in html1
    assert "Verificación de calidad" in html1
    assert "Estado observado" in html1
    assert "Verificado por" in html1
    assert "Pendiente de comprobación posterior" in html1
    assert "Aún no se revisa" not in html1
    assert "pidió revisar este evento" in html1
    assert "Respuesta del analista" in html1
    assert "comprobó el evento" in html1
    assert "Ver detalle técnico y cambios" in html1
    assert "Ver tabla técnica detallada" in html1
    assert "Trabajo actual" in html1
    assert "1 / 3" in html1
    assert "#1054" in html1
    assert "#1005" not in html1

    pagina2 = client.get(
        f"/jobs/{job.id}/seguimiento", query_string={"pagina": 2}
    )
    assert pagina2.status_code == 200
    html2 = pagina2.get_data(as_text=True)
    assert "2 / 3" in html2
    assert "#1054" not in html2
    assert "#1005" not in html2

    pagina3 = client.get(
        f"/jobs/{job.id}/seguimiento", query_string={"pagina": 3}
    )
    assert pagina3.status_code == 200
    html3 = pagina3.get_data(as_text=True)
    assert "3 / 3" in html3
    assert "#1005" in html3
    assert "#1054" not in html3

    filtrado = client.get(
        f"/jobs/{job.id}/seguimiento",
        query_string={
            "estado": "discrepancia",
            "fuente": "eventquery",
            "analista": "Jere",
            "revisor": "supervisor",
            "q": "csn_54",
        },
    )
    assert filtrado.status_code == 200
    html_filtrado = filtrado.get_data(as_text=True)
    assert "1 evento" in html_filtrado
    assert "#1054" in html_filtrado
    assert "#1005" not in html_filtrado

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "tester", "password": "secret"},
    )
    assert client.get(f"/jobs/{job.id}/seguimiento").status_code == 403


def test_trabajo_de_otro_supervisor_muestra_verificacion_previa(
    app, client
):
    from flask import url_for

    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    solicitud, job_verificador = _escenario_publicacion_actualizada(
        admin, asignado
    )
    quality_tracking.verificar_casos_trabajo(job_verificador.id)

    cgonzalez = User(
        username="cgonzalez",
        role="analista",
        analyst_code="cris",
        email="cgonzalez@example.org",
    )
    cgonzalez.set_password("secret")
    cgonzalez.roles.append(UserRole(role="supervisor"))
    db.session.add(cgonzalez)
    db.session.commit()

    otro_job = _trabajo(
        cgonzalez,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 17, 2, 47, tzinfo=UTC),
        fuentes=("eventquery", "seiscomp"),
    )

    # El episodio ya confirmado no se vuelve a verificar ni se duplica.
    assert quality_tracking.verificar_casos_trabajo(otro_job.id)[
        "observaciones"
    ] == 0
    observaciones = db.session.execute(
        db.select(EventCaseObservation)
    ).scalars().all()
    assert len(observaciones) == 1
    assert observaciones[0].job_id == job_verificador.id

    # Otro episodio cerrado y aún sin observación debe aparecer pendiente.
    job_original = db.session.get(Job, solicitud.job_id)
    evento_pendiente = _evento_publicacion(
        event_id="eventquery:009999",
        event_time="2026-12-12 10:00:00",
        local_event_id="seiscomp:009999",
    )
    pendiente = _solicitud(
        job_original,
        admin,
        asignado,
        [evento_pendiente],
        status="cerrada",
        closing_note="Pendiente",
        closed_at=datetime(2026, 12, 15, 22, 0, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 20, 0, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(pendiente)

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "cgonzalez", "password": "secret"},
    )
    job_html = client.get(f"/jobs/{otro_job.id}").get_data(as_text=True)
    assert "Trazabilidad de revisiones anteriores" in job_html
    assert "Total: 2" in job_html
    assert "Confirmados: 1" in job_html
    assert "Pendientes de comprobación: 1" in job_html
    assert "Verificado en este trabajo: 0" in job_html
    assert "Verificación previa en otro trabajo: 1" in job_html
    assert "Ver pendientes (1)" in job_html
    assert f"/jobs/{otro_job.id}/seguimiento" in job_html

    seguimiento_html = client.get(
        f"/jobs/{otro_job.id}/seguimiento"
    ).get_data(as_text=True)
    assert f"#{solicitud.id}" in seguimiento_html
    assert f"#{pendiente.id}" in seguimiento_html
    assert job_verificador.id[:8] in seguimiento_html
    assert "Verificado por" in seguimiento_html
    assert "Previo" in seguimiento_html
    assert "Sin observación" in seguimiento_html
    assert "Pendiente" in seguimiento_html
    assert "Pendiente de comprobación posterior" in seguimiento_html
    assert "Aún no se revisa" not in seguimiento_html
    assert (
        "La solicitud está cerrada. Aún no hay un trabajo posterior "
        "que haya comprobado este evento."
    ) in " ".join(seguimiento_html.split())

    with app.test_request_context():
        revision_url = url_for(
            "revisiones.detalle", request_id=solicitud.id
        )
    revision_html = client.get(revision_url).get_data(as_text=True)
    assert "Seguimiento posterior" in revision_html
    assert "Confirmado" in revision_html

    with app.test_request_context():
        pendiente_url = url_for(
            "revisiones.detalle", request_id=pendiente.id
        )
    revision_pendiente_html = client.get(pendiente_url).get_data(
        as_text=True
    )
    texto_pendiente = " ".join(revision_pendiente_html.split())
    assert "Seguimiento posterior" in revision_pendiente_html
    assert "Pendiente de comprobación posterior" in texto_pendiente
    assert "Aún no se revisa" not in revision_pendiente_html
    assert (
        "La solicitud está cerrada. Aún no hay un trabajo posterior "
        "que haya comprobado este evento."
    ) in texto_pendiente


def test_trabajo_y_solicitud_muestran_seguimiento_supervisor(
    app, client
):
    from flask import url_for

    admin = User.query.filter_by(username="tester").one()
    _analista()
    supervisor = User(
        username="supervisor",
        role="supervisor",
        analyst_code="sup",
        email="supervisor@example.org",
    )
    supervisor.set_password("secret")
    db.session.add(supervisor)
    db.session.commit()
    solicitud, new_job = _escenario_publicacion_actualizada(
        admin, supervisor
    )
    quality_tracking.verificar_casos_trabajo(new_job.id)

    client.post("/logout")
    respuesta = client.post(
        "/login",
        data={"username": "supervisor", "password": "secret"},
    )
    assert respuesta.status_code == 302

    job_html = client.get(f"/jobs/{new_job.id}").get_data(as_text=True)
    assert "Trazabilidad de revisiones anteriores" in job_html
    assert "Ver todos los eventos y filtros" in job_html
    assert f"/jobs/{new_job.id}/seguimiento" in job_html
    assert "Confirmados: 1" in job_html
    assert f"#{solicitud.id}" not in job_html
    assert "Ver historia entre trabajos" not in job_html

    with app.test_request_context():
        url_revision = url_for(
            "revisiones.detalle", request_id=solicitud.id
        )
    revision_html = client.get(url_revision).get_data(as_text=True)
    assert "Seguimiento posterior" in revision_html
    assert "¿Cómo se verifica el seguimiento?" in revision_html
    assert "Estado observado" in revision_html
    assert "Confirmado" in revision_html
    assert new_job.id[:8] in revision_html


def _evento_revision_local(**kwargs):
    evento = _evento_seiscomp(**kwargs)
    evento["observation"] = (
        "Evento actualizado en el catálogo local"
    )
    return evento


def _escenario_cadena_cuatro_trabajos(admin: User, asignado: User):
    job_a = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 15, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 16, 11, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(job_a)
    request_a = _solicitud(
        job_a,
        admin,
        asignado,
        [_evento_revision_local()],
        status="cerrada",
        closing_note="Actualizado",
        closed_at=datetime(2026, 12, 15, 21, 42, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 19, 59, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(request_a)

    job_b = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 16, 16, 49, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    actualizado = _evento_seiscomp(
        event_time="2026-12-09 00:27:54",
        latitude=-18.272,
        longitude=-69.176,
        depth_km=95.2,
        magnitude=2.6,
        origin_id="NLL.new",
    )
    _local_seiscomp(job_b, actualizado)
    resultado_b = quality_tracking.verificar_casos_trabajo(job_b.id)
    assert resultado_b["confirmados"] == 1
    observacion_b = db.session.execute(
        db.select(EventCaseObservation).where(
            EventCaseObservation.job_id == job_b.id
        )
    ).scalar_one()
    observacion_b.observed_at = datetime(
        2026, 12, 16, 17, 0, tzinfo=UTC
    )
    db.session.commit()

    job_c = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 17, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 17, 9, 0, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(job_c, actualizado)
    evento_c = {
        **actualizado,
        "observation": (
            "Evento actualizado nuevamente en el catálogo local"
        ),
    }
    request_c = _solicitud(
        job_c,
        admin,
        asignado,
        [evento_c],
        status="cerrada",
        closing_note="Actualizado nuevamente",
        closed_at=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
        created_at=datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(request_c)

    job_d = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 18, 8, 0, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(job_d, actualizado)
    resultado_d = quality_tracking.verificar_casos_trabajo(job_d.id)
    assert resultado_d["discrepancias"] == 1
    observacion_d = db.session.execute(
        db.select(EventCaseObservation).where(
            EventCaseObservation.job_id == job_d.id
        )
    ).scalar_one()
    observacion_d.observed_at = datetime(
        2026, 12, 18, 9, 0, tzinfo=UTC
    )
    db.session.commit()
    return (
        job_a,
        request_a,
        job_b,
        job_c,
        request_c,
        job_d,
    )


def test_historia_completa_entre_cuatro_trabajos(app, client):
    from flask import url_for

    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    (
        job_a,
        request_a,
        job_b,
        job_c,
        request_c,
        job_d,
    ) = _escenario_cadena_cuatro_trabajos(admin, asignado)
    supervisor = User(
        username="supervisor",
        role="supervisor",
        analyst_code="sup",
        email="supervisor@example.org",
    )
    supervisor.set_password("secret")
    db.session.add(supervisor)
    db.session.commit()

    casos = db.session.execute(db.select(EventCase)).scalars().all()
    episodios = (
        db.session.execute(db.select(EventCaseEpisode)).scalars().all()
    )
    assert len(casos) == 1
    assert len(episodios) == 2

    listado = quality_tracking.listar_observaciones_trabajo(job_b.id)
    assert listado["total"] == 1
    historia = listado["items"][0]
    assert [hito.tipo for hito in historia.hitos] == [
        "solicitud",
        "respuesta",
        "verificacion",
        "solicitud",
        "respuesta",
        "verificacion",
    ]
    assert [hito.job_id for hito in historia.hitos] == [
        job_a.id,
        job_a.id,
        job_b.id,
        job_c.id,
        job_c.id,
        job_d.id,
    ]
    assert historia.trabajos == [
        job_a.id,
        job_b.id,
        job_c.id,
        job_d.id,
    ]
    assert historia.verification_status == "discrepancia"
    assert historia.observation.job_id == job_d.id
    assert listado["resumen"]["total"] == 1
    assert listado["resumen"]["discrepancia"] == 1
    assert listado["resumen"]["de_este_trabajo"] == 1
    assert len(listado["filas_tecnicas"]) == 2
    assert quality_tracking.listar_observaciones_trabajo(
        job_b.id, estado="confirmado"
    )["total"] == 0
    assert quality_tracking.listar_observaciones_trabajo(
        job_b.id, estado="discrepancia"
    )["total"] == 1
    assert quality_tracking.listar_observaciones_trabajo(
        job_b.id, q=job_d.id[:8]
    )["total"] == 1
    assert quality_tracking.listar_observaciones_trabajo(
        job_b.id, q=str(request_c.id)
    )["total"] == 1

    historias_solicitud = quality_tracking.seguimiento_solicitud(
        request_a.id, job_id_actual=job_a.id
    )
    assert len(historias_solicitud) == 1
    historia_solicitud = next(iter(historias_solicitud.values()))
    assert historia_solicitud.trabajos == [
        job_a.id,
        job_b.id,
        job_c.id,
        job_d.id,
    ]

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "supervisor", "password": "secret"},
    )
    html = client.get(f"/jobs/{job_b.id}/seguimiento").get_data(
        as_text=True
    )
    for job in (job_a, job_b, job_c, job_d):
        assert job.id[:8] in html
    assert f"#{request_a.id}" in html
    assert f"#{request_c.id}" in html
    assert "Historia entre 4 trabajos" in html
    assert "2 solicitudes" in html
    assert "4 trabajos" in html
    assert "Ver historia entre trabajos (6 pasos)" in html
    assert "Última comprobación:" in html
    assert "Trabajo actual" in html
    assert "No coincide" in html
    assert "Sin cambios detectados" in html

    job_html = client.get(f"/jobs/{job_b.id}").get_data(as_text=True)
    assert "Ver todos los eventos y filtros" in job_html
    assert "Ver discrepancias (1)" in job_html
    assert "Total: 1" in job_html
    assert "Discrepancias: 1" in job_html
    assert job_d.id[:8] not in job_html
    assert "Ver historia entre trabajos" not in job_html

    with app.test_request_context():
        revision_url = url_for(
            "revisiones.detalle", request_id=request_a.id
        )
    revision_html = client.get(revision_url).get_data(as_text=True)
    assert "Seguimiento posterior" in revision_html
    assert f"#{request_c.id}" in revision_html
    assert job_c.id[:8] in revision_html
    assert job_d.id[:8] in revision_html
    assert "Historia entre 4 trabajos" in revision_html


def test_trazabilidad_global_filtra_por_fecha_del_evento(app, client):
    admin = User.query.filter_by(username="tester").one()
    asignado = _analista()
    (
        job_a,
        request_a,
        job_b,
        job_c,
        request_c,
        job_d,
    ) = _escenario_cadena_cuatro_trabajos(admin, asignado)

    actualizado = _evento_seiscomp(
        event_time="2026-12-09 00:27:54",
        latitude=-18.272,
        longitude=-69.176,
        depth_km=95.2,
        magnitude=2.6,
        origin_id="NLL.new",
    )
    job_e = _trabajo(
        admin,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2027, 1, 31, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2027, 1, 10, 9, 0, tzinfo=UTC),
        fuentes=("seiscomp",),
    )
    _local_seiscomp(job_e, actualizado)
    request_e = _solicitud(
        job_e,
        admin,
        asignado,
        [
            {
                **actualizado,
                "observation": (
                    "Evento actualizado nuevamente en enero"
                ),
            }
        ],
        status="cerrada",
        closing_note="Actualizado en enero",
        closed_at=datetime(2027, 1, 11, 12, 0, tzinfo=UTC),
        created_at=datetime(2027, 1, 10, 10, 0, tzinfo=UTC),
    )
    quality_tracking.registrar_episodio_solicitud(request_e)

    diciembre = quality_tracking.listar_historias_eventos(
        desde="2026-12-01",
        hasta="2026-12-31",
    )
    assert diciembre["total"] == 1
    assert diciembre["resumen"]["total"] == 1
    assert diciembre["resumen"]["discrepancia"] == 1
    historia = diciembre["items"][0]
    assert historia.verification_status == "discrepancia"
    assert len(historia.episodios) == 3
    assert any(
        episodio.request_id == request_e.id
        for episodio in historia.episodios
    )
    assert historia.trabajos == [
        job_a.id,
        job_b.id,
        job_c.id,
        job_d.id,
        job_e.id,
    ]
    assert any(
        hito.tipo == "solicitud" and hito.job_id == job_e.id
        for hito in historia.hitos
    )

    enero = quality_tracking.listar_historias_eventos(
        desde="2027-01-01",
        hasta="2027-01-31",
    )
    assert enero["total"] == 0

    rango_cruce = quality_tracking.listar_historias_eventos(
        desde="2026-12-09",
        hasta="2027-01-15",
    )
    assert rango_cruce["total"] == 1
    invertido = quality_tracking.listar_historias_eventos(
        desde="2027-01-15",
        hasta="2026-12-09",
    )
    assert invertido["total"] == 1
    assert invertido["filtros"]["desde"] == "2026-12-09"
    assert invertido["filtros"]["hasta"] == "2027-01-15"

    assert quality_tracking.listar_historias_eventos(
        fuente="seiscomp"
    )["total"] == 1
    assert quality_tracking.listar_historias_eventos(
        fuente="eventquery"
    )["total"] == 0
    assert quality_tracking.listar_historias_eventos(
        estado="confirmado"
    )["total"] == 0
    assert quality_tracking.listar_historias_eventos(
        estado="discrepancia"
    )["total"] == 1
    assert quality_tracking.listar_historias_eventos(
        q=str(request_e.id)
    )["total"] == 1
    assert quality_tracking.listar_historias_eventos(
        q=job_e.id[:8]
    )["total"] == 1

    assert quality_tracking.listar_observaciones_trabajo(
        job_b.id, desde="2027-01-01", hasta="2027-01-31"
    )["total"] == 0
    assert quality_tracking.listar_observaciones_trabajo(
        job_b.id, desde="2026-12-01", hasta="2026-12-31"
    )["total"] == 1

    supervisor = User(
        username="supervisor",
        role="supervisor",
        analyst_code="sup",
        email="supervisor@example.org",
    )
    supervisor.set_password("secret")
    db.session.add(supervisor)
    db.session.commit()

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "supervisor", "password": "secret"},
    )
    indicadores = client.get("/revisiones/seguimiento").get_data(
        as_text=True
    )
    assert "/revisiones/seguimiento/eventos" in indicadores

    html = client.get(
        "/revisiones/seguimiento/eventos",
        query_string={
            "desde": "2026-12-01",
            "hasta": "2026-12-31",
            "estado": "discrepancia",
            "fuente": "seiscomp",
            "q": str(request_e.id),
        },
    ).get_data(as_text=True)
    assert "Trazabilidad de eventos" in html
    assert "1 evento" in html
    assert "con fecha entre 2026-12-01 y 2026-12-31" in html
    assert "Historia entre 5 trabajos" in html
    assert "Ver historia entre trabajos (8 pasos)" in html
    assert f"#{request_a.id}" in html
    assert f"#{request_c.id}" in html
    assert f"#{request_e.id}" in html
    assert "No hay eventos de seguimiento con estos filtros." not in html

    vacio = client.get(
        "/revisiones/seguimiento/eventos",
        query_string={"desde": "2027-01-01", "hasta": "2027-01-31"},
    ).get_data(as_text=True)
    assert "0 eventos" in vacio
    assert "No hay eventos de seguimiento con estos filtros." in vacio

    job_html = client.get(
        f"/jobs/{job_b.id}/seguimiento",
        query_string={"desde": "2026-12-01", "hasta": "2026-12-31"},
    ).get_data(as_text=True)
    assert "1 evento" in job_html
    assert f"#{request_a.id}" in job_html

    job_vacio = client.get(
        f"/jobs/{job_b.id}/seguimiento",
        query_string={"desde": "2027-01-01", "hasta": "2027-01-31"},
    ).get_data(as_text=True)
    assert "0 eventos" in job_vacio
    assert "No hay registros de seguimiento con estos filtros." in job_vacio

    client.post("/logout")
    client.post(
        "/login",
        data={"username": "tester", "password": "secret"},
    )
    assert client.get("/revisiones/seguimiento/eventos").status_code == 403


def test_trazabilidad_global_pagina_eventos_por_fecha(app):
    base = datetime(2026, 12, 1, tzinfo=UTC)
    for indice in range(22):
        momento = base + timedelta(hours=indice)
        event_time = momento.strftime("%Y-%m-%d %H:%M:%S")
        caso = EventCase(
            source_id="seiscomp",
            local_source_id="seiscomp",
            local_source_event_id=f"csn_global_{indice}",
            fingerprint=f"{indice:064d}",
            event_time=event_time,
            original_analyst="Jere",
            snapshot={
                "event_id": f"seiscomp:{indice:06d}",
            },
            status="pendiente_verificacion",
        )
        episodio = EventCaseEpisode(
            case=caso,
            request_id=5000 + indice,
            request_event_id=6000 + indice,
            job_id=None,
            source_id="seiscomp",
            event_time=event_time,
            analyst="Jere",
            created_by_username="supervisor",
            request_status="cerrada",
            episode_status="pendiente_verificacion",
            snapshot={
                "event_id": f"seiscomp:{indice:06d}",
            },
            opened_at=momento,
            closed_at=momento + timedelta(hours=1),
        )
        db.session.add_all([caso, episodio])
    db.session.commit()

    primera = quality_tracking.listar_historias_eventos(per_page=20)
    assert primera["total"] == 22
    assert primera["pages"] == 2
    assert len(primera["items"]) == 20
    assert primera["items"][0].event_id == "seiscomp:000021"
    assert primera["items"][-1].event_id == "seiscomp:000002"

    segunda = quality_tracking.listar_historias_eventos(
        page=2, per_page=20
    )
    assert len(segunda["items"]) == 2
    assert segunda["items"][0].event_id == "seiscomp:000001"
    assert segunda["items"][1].event_id == "seiscomp:000000"
