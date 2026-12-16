"""Pruebas del esquema normalizado en tablas hijas."""

from __future__ import annotations

from datetime import UTC, datetime

from app.extensions import db
from app.models import (
    CatalogRequest,
    CatalogRequestSource,
    Job,
    JobSource,
    JobSourceCapability,
    ReviewRequest,
    ReviewRequestCCRecipient,
    ReviewRequestEvent,
    ReviewRequestEventWaveform,
    User,
    UserAnalystAlias,
    nuevo_uuid,
    utcnow,
)


def _usuarios():
    admin = User.query.filter_by(username="tester").one()
    analista = User(
        username="normaliza-analista",
        role="analista",
        analyst_code="norma",
        email="norma@example.org",
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    return admin, analista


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


def test_alias_de_analista_se_guardan_en_tabla_hija(app):
    usuario = User(
        username="alias-normalizado",
        role="analista",
        analyst_code="alias",
        analyst_aliases="AliasUno, AliasDos; AliasUno",
    )
    usuario.set_password("secret")
    db.session.add(usuario)
    db.session.commit()

    filas = (
        db.session.execute(
            db.select(UserAnalystAlias)
            .where(UserAnalystAlias.user_id == usuario.id)
            .order_by(UserAnalystAlias.orden)
        )
        .scalars()
        .all()
    )
    assert [fila.alias for fila in filas] == ["AliasUno", "AliasDos"]
    assert usuario.analyst_aliases == "AliasUno, AliasDos"
    ids_originales = {fila.alias: fila.id for fila in filas}

    usuario.analyst_aliases = "AliasDos; Nuevo"
    db.session.commit()
    db.session.expire_all()
    actualizado = db.session.get(User, usuario.id)
    assert actualizado.analyst_aliases == "AliasDos, Nuevo"
    filas = (
        db.session.execute(
            db.select(UserAnalystAlias)
            .where(UserAnalystAlias.user_id == usuario.id)
            .order_by(UserAnalystAlias.orden)
        )
        .scalars()
        .all()
    )
    assert [fila.alias for fila in filas] == ["AliasDos", "Nuevo"]
    assert filas[0].id == ids_originales["AliasDos"]


def test_fuentes_directas_se_guardan_como_filas(app):
    admin, _analista = _usuarios()
    solicitud = CatalogRequest(
        mode="ssh",
        period_start=datetime(2026, 1, 1, tzinfo=UTC),
        period_end=datetime(2026, 1, 31, tzinfo=UTC),
        status="queued",
        requested_by_id=admin.id,
        direct_sources=[
            {
                "id": "central",
                "alias": "Central",
                "format": "local_db",
            },
            {"id": "central", "alias": "Duplicada", "format": "x"},
        ],
    )
    db.session.add(solicitud)
    db.session.commit()

    filas = (
        db.session.execute(
            db.select(CatalogRequestSource)
            .where(CatalogRequestSource.request_id == solicitud.id)
            .order_by(CatalogRequestSource.orden)
        )
        .scalars()
        .all()
    )
    assert len(filas) == 1
    assert filas[0].source_id == "central"
    assert filas[0].alias == "Central"
    assert filas[0].formato == "local_db"
    assert solicitud.direct_sources == [
        {"id": "central", "alias": "Central", "format": "local_db"}
    ]

    solicitud.direct_sources = ["central"]
    db.session.commit()
    assert solicitud.direct_sources == [
        {"id": "central", "alias": "", "format": ""}
    ]


def test_capacidades_de_fuente_se_guardan_como_filas(app):
    job = _job()
    fuente = JobSource(
        job_id=job.id,
        kind="seiscomp",
        alias="SeisComp",
        capabilities=["arribos", "eventos", "arribos"],
    )
    db.session.add(fuente)
    db.session.commit()

    filas = (
        db.session.execute(
            db.select(JobSourceCapability)
            .where(JobSourceCapability.job_source_id == fuente.id)
            .order_by(JobSourceCapability.orden)
        )
        .scalars()
        .all()
    )
    assert [fila.capability for fila in filas] == ["arribos", "eventos"]
    assert fuente.capabilities == ["arribos", "eventos"]
    assert fuente.capacidades == {"arribos", "eventos"}

    fuente.capabilities = {"eventos": True, "inventario": True}
    db.session.commit()
    assert fuente.capacidades == {"eventos", "inventario"}


def test_copias_de_revision_se_guardan_como_destinatarios(app):
    admin, analista = _usuarios()
    job = _job()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
        email_cc="uno@example.org, DOS@example.org; uno@example.org",
    )
    db.session.add(solicitud)
    db.session.commit()

    filas = (
        db.session.execute(
            db.select(ReviewRequestCCRecipient)
            .where(
                ReviewRequestCCRecipient.request_id == solicitud.id
            )
            .order_by(ReviewRequestCCRecipient.orden)
        )
        .scalars()
        .all()
    )
    assert [fila.email for fila in filas] == [
        "uno@example.org",
        "DOS@example.org",
    ]
    assert solicitud.email_cc == "uno@example.org, DOS@example.org"

    solicitud.email_cc = None
    db.session.commit()
    assert solicitud.email_cc is None
    assert (
        db.session.execute(
            db.select(ReviewRequestCCRecipient).where(
                ReviewRequestCCRecipient.request_id == solicitud.id
            )
        )
        .scalars()
        .all()
        == []
    )


def test_ondas_de_evento_se_guardan_en_tabla_hija(app):
    admin, analista = _usuarios()
    job = _job()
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
    evento = ReviewRequestEvent(
        request_id=solicitud.id,
        source_id="seiscomp",
        event_id="seiscomp:000001",
        ondas={
            "consultadas": 5,
            "disponibles": 4,
            "sin_datos": 1,
            "consultado_en": "2026-12-15T12:00:00+00:00",
        },
    )
    db.session.add(evento)
    db.session.commit()

    fila = db.session.get(ReviewRequestEventWaveform, evento.id)
    assert fila is not None
    assert fila.consultadas == 5
    assert fila.disponibles == 4
    assert fila.sin_datos == 1
    assert evento.ondas == {
        "consultadas": 5,
        "disponibles": 4,
        "sin_datos": 1,
        "consultado_en": "2026-12-15T12:00:00+00:00",
    }

    evento.ondas = {
        "consultadas": 8,
        "disponibles": 6,
        "sin_datos": 2,
        "consultado_en": "2026-12-16T08:30:00+00:00",
    }
    db.session.commit()
    db.session.expire_all()
    actualizado = db.session.get(ReviewRequestEvent, evento.id)
    assert actualizado.ondas == {
        "consultadas": 8,
        "disponibles": 6,
        "sin_datos": 2,
        "consultado_en": "2026-12-16T08:30:00+00:00",
    }
    assert (
        db.session.execute(
            db.select(ReviewRequestEventWaveform).where(
                ReviewRequestEventWaveform.event_id == evento.id
            )
        )
        .scalars()
        .all()
        .__len__()
        == 1
    )

    actualizado.ondas = None
    db.session.commit()
    assert db.session.get(ReviewRequestEventWaveform, evento.id) is None
    assert evento.ondas is None
