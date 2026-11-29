"""Pruebas del flujo de borrador de solicitudes de revisión."""

from __future__ import annotations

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
from app.services import review
from app.services.workspace import crear_workspace


def _usuarios():
    admin = User.query.filter_by(username="tester").one()
    analista = User(
        username="borrador-analista",
        role="analista",
        analyst_code="borrador",
        email="borrador@csn.uchile.cl",
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    return admin, analista


def _borrador(creado_por: User, asignado: User):
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 11, 1, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.flush()
    workspace = crear_workspace(job.id)
    carpeta = workspace / "revisiones"
    carpeta.mkdir(parents=True, exist_ok=True)
    reporte = carpeta / "borrador.pdf"
    reporte.write_bytes(b"%PDF-1.4 borrador")
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=creado_por.id,
        assigned_to_id=asignado.id,
        status="borrador",
        notified_at=utcnow(),
        report_path="revisiones/borrador.pdf",
        report_name="borrador.pdf",
        report_format="pdf",
        email_skipped=False,
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seiscomp",
            event_id="seiscomp:000001",
            source_event_id="csn_prueba",
            fila_catalogo=0,
            event_time="2026-11-01 00:00:00",
        )
    )
    db.session.commit()
    return solicitud, reporte


def _entrar_como(client, username: str):
    client.post("/logout")
    respuesta = client.post(
        "/login",
        data={"username": username, "password": "secret"},
    )
    assert respuesta.status_code == 302


def test_analista_asignado_no_ve_el_borrador(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    _entrar_como(client, "borrador-analista")

    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 403

    listado = client.get("/revisiones")
    assert listado.status_code == 200
    html = listado.get_data(as_text=True)
    assert f"/revisiones/{solicitud.id}" not in html


def test_creador_revisa_y_envia_borrador_sin_correo(app, client, login):
    admin, analista = _usuarios()
    solicitud, reporte = _borrador(admin, analista)
    login()

    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 200
    html = detalle.get_data(as_text=True)
    assert "Borrador pendiente de envío" in html
    assert "He revisado el PDF" in html
    assert "Enviar solicitud" in html
    assert "Descartar borrador" in html
    assert f'href="/revisiones/{solicitud.id}/pdf?inline=1"' in html

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={"revisado": "1", "notificar": "0"},
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"
    assert solicitud.email_skipped is True
    assert solicitud.email_sent_at is None
    assert reporte.is_file()

    _entrar_como(client, "borrador-analista")
    detalle = client.get(f"/revisiones/{solicitud.id}")
    assert detalle.status_code == 200
    assert "Aceptar solicitud" in detalle.get_data(as_text=True)


def test_no_envia_sin_marcar_he_revisado_el_pdf(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={"notificar": "0"},
        follow_redirects=True,
    )
    assert respuesta.status_code == 200
    assert "He revisado el PDF" in respuesta.get_data(as_text=True)
    db.session.refresh(solicitud)
    assert solicitud.status == "borrador"


def test_error_de_correo_mantiene_el_borrador(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    app.config["MAIL_SUPPRESS_SEND"] = False

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={
            "revisado": "1",
            "notificar": "1",
            "adjuntar_pdf": "1",
        },
        follow_redirects=True,
    )
    assert respuesta.status_code == 200
    assert "No se pudo enviar el correo" in respuesta.get_data(as_text=True)
    db.session.refresh(solicitud)
    assert solicitud.status == "borrador"
    assert solicitud.email_error
    assert solicitud.email_sent_at is None


def test_descartar_borrador_libera_los_eventos(app, client, login):
    admin, analista = _usuarios()
    solicitud, reporte = _borrador(admin, analista)
    login()
    request_id = solicitud.id
    job_id = solicitud.job_id

    assert review.conflictos(job_id, "seiscomp", ["seiscomp:000001"])

    respuesta = client.post(f"/revisiones/{request_id}/descartar")
    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith("/revisiones")

    assert db.session.get(ReviewRequest, request_id) is None
    assert not reporte.exists()
    assert review.conflictos(job_id, "seiscomp", ["seiscomp:000001"]) == []


def test_analista_no_puede_descartar_borrador_ajeno(app, client):
    admin, analista = _usuarios()
    otro = User(username="borrador-otro", role="analista")
    otro.set_password("secret")
    db.session.add(otro)
    db.session.commit()
    solicitud, _reporte = _borrador(admin, analista)
    _entrar_como(client, "borrador-otro")

    respuesta = client.post(f"/revisiones/{solicitud.id}/descartar")
    assert respuesta.status_code == 403
    assert db.session.get(ReviewRequest, solicitud.id) is not None


def _enviar_sin_correo(client, solicitud):
    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={"revisado": "1", "notificar": "0"},
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"
    assert solicitud.email_skipped is True
    assert solicitud.email_sent_at is None


def test_notificar_despues_de_enviar_sin_correo(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    _enviar_sin_correo(client, solicitud)
    fecha_solicitud = solicitud.notified_at

    listado = client.get("/revisiones")
    html = listado.get_data(as_text=True)
    assert "Pendiente" in html
    assert "Notificar" in html
    assert "#notificacion" in html

    detalle = client.get(f"/revisiones/{solicitud.id}")
    html = detalle.get_data(as_text=True)
    assert 'id="notificacion"' in html
    assert "Enviar notificación" in html
    assert "La solicitud se envió sin correo" in html

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/notificar",
        data={"adjuntar_pdf": "1"},
        follow_redirects=True,
    )
    assert respuesta.status_code == 200
    assert "Notificación enviada" in respuesta.get_data(as_text=True)

    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"
    assert solicitud.email_sent_at is not None
    assert solicitud.email_skipped is False
    assert solicitud.email_to == analista.email
    assert solicitud.notified_at == fecha_solicitud
    correo = (
        crear_workspace(solicitud.job_id)
        / "revisiones"
        / f"correo_{solicitud.id}.eml"
    )
    assert correo.is_file()

    detalle = client.get(f"/revisiones/{solicitud.id}")
    html = detalle.get_data(as_text=True)
    assert "Enviado a" in html
    assert 'id="notificacion"' not in html


def test_notificar_solicitud_en_proceso(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    _enviar_sin_correo(client, solicitud)

    _entrar_como(client, "borrador-analista")
    respuesta = client.post(f"/revisiones/{solicitud.id}/aceptar")
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"

    _entrar_como(client, "tester")
    detalle = client.get(f"/revisiones/{solicitud.id}")
    html = detalle.get_data(as_text=True)
    assert "aviso tardío" in html

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/notificar",
        data={"adjuntar_pdf": "1"},
        follow_redirects=True,
    )
    assert respuesta.status_code == 200
    db.session.refresh(solicitud)
    assert solicitud.status == "en_proceso"
    assert solicitud.email_sent_at is not None
    assert solicitud.email_skipped is False


def test_no_se_notifica_una_solicitud_cerrada(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    _enviar_sin_correo(client, solicitud)
    solicitud.status = "cerrada"
    db.session.commit()

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/notificar",
        data={"adjuntar_pdf": "1"},
    )
    assert respuesta.status_code == 403
    db.session.refresh(solicitud)
    assert solicitud.email_sent_at is None


def test_otro_analista_no_puede_notificar(app, client, login):
    admin, analista = _usuarios()
    otro = User(username="borrador-otro-notifica", role="analista")
    otro.set_password("secret")
    db.session.add(otro)
    db.session.commit()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    _enviar_sin_correo(client, solicitud)

    _entrar_como(client, "borrador-otro-notifica")
    respuesta = client.post(
        f"/revisiones/{solicitud.id}/notificar",
        data={"adjuntar_pdf": "1"},
    )
    assert respuesta.status_code == 403
    db.session.refresh(solicitud)
    assert solicitud.email_sent_at is None


def test_notificacion_obligatoria_fuerza_el_correo(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    app.config["RCS_NOTIFICACION_OBLIGATORIA"] = True

    detalle = client.get(f"/revisiones/{solicitud.id}")
    html = detalle.get_data(as_text=True)
    assert 'id="revision-enviar-notificar-no"' not in html
    assert 'id="revision-enviar-notificar-si"' in html
    assert "La notificación por correo es obligatoria" in html

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={
            "revisado": "1",
            "notificar": "0",
            "adjuntar_pdf": "1",
        },
    )
    assert respuesta.status_code == 302
    db.session.refresh(solicitud)
    assert solicitud.status == "notificada"
    assert solicitud.email_sent_at is not None
    assert solicitud.email_skipped is False


def test_notificacion_obligatoria_exige_adjunto(app, client, login):
    admin, analista = _usuarios()
    solicitud, _reporte = _borrador(admin, analista)
    login()
    app.config["RCS_NOTIFICACION_OBLIGATORIA"] = True

    respuesta = client.post(
        f"/revisiones/{solicitud.id}/enviar",
        data={"revisado": "1", "notificar": "0"},
        follow_redirects=True,
    )
    assert respuesta.status_code == 200
    assert "adjuntar el PDF" in respuesta.get_data(as_text=True)
    db.session.refresh(solicitud)
    assert solicitud.status == "borrador"
    assert solicitud.email_sent_at is None
