"""Pruebas del estado de revisión unificado por evento."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from app.extensions import db
from app.models import (
    Job,
    ReviewRequest,
    ReviewRequestEvent,
    User,
    nuevo_uuid,
    utcnow,
)
from app.services import review, review_drafts


class FakeRedis:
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


def _job() -> Job:
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    return job


def _usuarios():
    admin = User.query.filter_by(username="tester").first()
    otro = User(username="otro", role="analista", analyst_code="otro")
    otro.set_password("secret")
    db.session.add(otro)
    db.session.commit()
    return admin, otro


def _solicitud(job, admin, analista, evento, estado):
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status=estado,
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id=evento,
            source_event_id=evento,
            fila_catalogo=0,
            event_time="2026-10-01 00:00:00",
            latitude=-30.0,
            longitude=-71.0,
        )
    )
    db.session.commit()
    return solicitud


def _bandeja(
    monkeypatch, job, usuario, evento, estado="pendiente", fake=None
):
    fake = fake or FakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    review_drafts.agregar(
        job.id,
        usuario.id,
        {
            "fila": {
                "fuente": "seiscomp",
                "evento": evento,
                "fecha_hora": "2026-10-02 00:00:00",
                "latitud": -31.0,
                "longitud": -72.0,
            },
            "assigned_to_id": usuario.id,
            "kind": "solucion",
            "estado": estado,
        },
    )
    return fake


def test_estados_eventos_combina_solicitudes_y_bandejas(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _solicitud(job, admin, otro, "seiscomp:000001", "notificada")
    _solicitud(job, admin, otro, "seiscomp:000002", "cerrada")
    _bandeja(monkeypatch, job, otro, "seiscomp:000003")

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    notificada = estados[("seiscomp", "seiscomp:000001")]
    assert notificada["estado"] == "notificada"
    assert notificada["etiqueta"] == "Notificada"
    assert notificada["creada_por"] == "tester"
    assert notificada["asignada"] == "otro"
    assert notificada["activa"] is True

    cerrada = estados[("seiscomp", "seiscomp:000002")]
    assert cerrada["estado"] == "cerrada"
    assert cerrada["activa"] is False

    bandeja = estados[("seiscomp", "seiscomp:000003")]
    assert bandeja["estado"] == "en_bandeja"
    assert bandeja["bandeja_usuario"] == "otro"
    assert bandeja["propia"] is False


def test_estado_prioriza_solicitud_activa_sobre_bandeja(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _solicitud(job, admin, otro, "seiscomp:000001", "en_proceso")
    _bandeja(monkeypatch, job, otro, "seiscomp:000001")

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    info = estados[("seiscomp", "seiscomp:000001")]
    assert info["origen"] == "solicitud"
    assert info["estado"] == "en_proceso"


def test_estado_bandeja_propia_y_conflictos(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _solicitud(job, admin, otro, "seiscomp:000001", "notificada")
    _solicitud(job, admin, otro, "seiscomp:000002", "cerrada")
    fake = _bandeja(monkeypatch, job, otro, "seiscomp:000003")
    _bandeja(monkeypatch, job, admin, "seiscomp:000004", fake=fake)

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)
    propia = estados[("seiscomp", "seiscomp:000004")]
    assert propia["propia"] is True
    assert propia["estado"] == "en_bandeja"

    conflictos = review.conflictos(
        job.id,
        "seiscomp",
        [
            "seiscomp:000001",
            "seiscomp:000002",
            "seiscomp:000003",
            "seiscomp:000004",
        ],
        incluir_bandeja=True,
        user_id=admin.id,
    )
    por_evento = {
        conflicto["evento"]: conflicto for conflicto in conflictos
    }
    assert set(por_evento) == {
        "seiscomp:000001",
        "seiscomp:000003",
        "seiscomp:000004",
    }
    assert por_evento["seiscomp:000003"]["origen"] == "bandeja"
    assert por_evento["seiscomp:000004"]["propia"] is True
    assert "bandeja de otro" in review.texto_conflicto(
        por_evento["seiscomp:000003"]
    )
    assert "tu bandeja" in review.texto_conflicto(
        por_evento["seiscomp:000004"]
    )

    sin_bandeja = review.conflictos(
        job.id, "seiscomp", ["seiscomp:000003"]
    )
    assert sin_bandeja == []


def test_estado_permite_excluir_la_bandeja_propia(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _bandeja(monkeypatch, job, admin, "seiscomp:000001")

    estados = review.estados_eventos(
        job.id,
        ["seiscomp"],
        admin.id,
        excluir_bandeja_user_id=admin.id,
    )

    assert estados == {}
    assert review.texto_conflicto(
        {
            "origen": "solicitud",
            "solicitud_id": 7,
            "etiqueta": "Borrador",
        }
    ) == "El evento ya está en la solicitud #7 (Borrador)."


def test_estados_lee_bandejas_de_otros_usuarios(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    fake = _bandeja(monkeypatch, job, otro, "seiscomp:000001")
    fake.datos[review_drafts.clave(job.id, admin.id)] = json.dumps(
        [
            {
                "fila": {
                    "fuente": "seiscomp",
                    "evento": "seiscomp:000002",
                },
                "assigned_to_id": admin.id,
                "kind": "solucion",
            }
        ]
    )

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    assert estados[("seiscomp", "seiscomp:000001")]["bandeja_usuario"] == (
        "otro"
    )
    assert estados[("seiscomp", "seiscomp:000002")]["propia"] is True
