"""Pruebas de autenticación y acceso."""

from __future__ import annotations

from datetime import UTC, datetime

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import (
    Job,
    JobSource,
    ReviewRequest,
    ReviewRequestEvent,
    ReviewRequestNotification,
    User,
    nuevo_uuid,
    utcnow,
)
from app.services import review
from app.services.workspace import crear_workspace


def _solicitud_para(
    usuario: User,
    *,
    status: str = "notificada",
    email_sent: bool = True,
    creador: User | None = None,
    asignado: User | None = None,
) -> ReviewRequest:
    job = Job(
        id=nuevo_uuid(),
        status="done",
        created_by_id=(creador or usuario).id,
    )
    db.session.add(job)
    db.session.flush()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=(creador or usuario).id,
        assigned_to_id=(asignado or usuario).id,
        status=status,
        notified_at=utcnow(),
        email_sent_at=utcnow() if email_sent else None,
        email_skipped=not email_sent,
    )
    db.session.add(solicitud)
    db.session.flush()
    return solicitud


def test_perfil_alerta_al_analista_asignado_hasta_cerrar(
    client, login
):
    login()
    usuario = User.query.filter_by(username="tester").one()
    notificada = _solicitud_para(usuario, status="notificada")
    en_proceso = _solicitud_para(usuario, status="en_proceso")
    activa_cierre = _solicitud_para(usuario, status="notificada")
    cerrada = _solicitud_para(usuario, status="cerrada")
    sin_correo = _solicitud_para(
        usuario, status="notificada", email_sent=False
    )
    borrador = _solicitud_para(
        usuario, status="borrador", email_sent=False
    )
    otro = User(
        username="otro-alerta",
        role="analista",
        analyst_code="otro-alerta",
        email="otro-alerta@csn.uchile.cl",
    )
    otro.set_password("secret")
    db.session.add(otro)
    db.session.flush()
    ajena = _solicitud_para(
        otro, status="notificada", creador=otro, asignado=otro
    )
    db.session.commit()

    html = client.get("/perfil").get_data(as_text=True)
    assert 'id="alertas-revision-perfil"' in html
    assert f"Solicitud #{notificada.id}" in html
    assert f"Solicitud #{en_proceso.id}" in html
    assert f"Solicitud #{activa_cierre.id}" in html
    assert "Notificada" in html
    assert "En proceso" in html
    assert f"Solicitud #{cerrada.id}" not in html
    assert f"Solicitud #{sin_correo.id}" not in html
    assert f"Solicitud #{borrador.id}" not in html
    assert f"Solicitud #{ajena.id}" not in html

    activa_cierre.status = "cerrada"
    db.session.commit()
    html = client.get("/perfil").get_data(as_text=True)
    assert f"Solicitud #{activa_cierre.id}" not in html


def test_indicador_global_de_solicitudes_activas(client, login):
    login()
    usuario = User.query.filter_by(username="tester").one()
    activa = _solicitud_para(usuario, status="notificada")
    db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert 'id="alertas-revision-menu"' in html
    assert "Solicitudes de revisión activas" in html
    assert f"Solicitud #{activa.id}" in html
    assert "Notificada" in html
    assert f"/revisiones/{activa.id}" in html
    assert "/perfil#alertas-revision-perfil" in html

    activa.status = "cerrada"
    db.session.commit()
    html = client.get("/").get_data(as_text=True)
    assert 'id="alertas-revision-menu"' not in html
    assert "Solicitudes de revisión activas" not in html


def test_perfil_alerta_al_remitente_de_la_solicitud(client, login):
    login()
    admin = User.query.filter_by(username="tester").one()
    analista = User(
        username="analista-alerta",
        role="analista",
        analyst_code="alerta",
        email="analista-alerta@csn.uchile.cl",
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.flush()
    solicitud = _solicitud_para(
        admin,
        status="notificada",
        creador=admin,
        asignado=analista,
    )
    db.session.add(
        ReviewRequestNotification(
            request_id=solicitud.id,
            sender_id=admin.id,
            channel="correo",
            status="enviado",
            sent_at=utcnow(),
        )
    )
    db.session.commit()

    html = client.get("/perfil").get_data(as_text=True)
    assert 'id="alertas-revision-perfil"' in html
    assert f"Solicitud #{solicitud.id}" in html
    assert "Notificada" in html

    solicitud.status = "cerrada"
    db.session.commit()
    html = client.get("/perfil").get_data(as_text=True)
    assert f"Solicitud #{solicitud.id}" not in html


def test_dashboard_requiere_login(client):
    respuesta = client.get("/")

    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]


def test_login_correcto(client):
    respuesta = client.post(
        "/login",
        data={"username": "tester", "password": "secret"},
        follow_redirects=True,
    )

    assert respuesta.status_code == 200
    assert "Trabajos" in respuesta.get_data(as_text=True)


def test_login_incorrecto(client):
    respuesta = client.post(
        "/login",
        data={"username": "tester", "password": "mala"},
    )

    assert respuesta.status_code == 200
    assert "incorrectos" in respuesta.get_data(as_text=True)


def test_dashboard_prioriza_solicitud(client, login):
    login()

    html = client.get("/").get_data(as_text=True)

    assert "Nuevo trabajo" in html
    assert "Solicitar catálogos" not in html


def test_logout_cierra_sesion(client):
    client.post("/login", data={"username": "tester", "password": "secret"})

    respuesta = client.post("/logout")

    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]


def test_next_externo_se_ignora(client):
    respuesta = client.post(
        "/login?next=https://ejemplo.cl",
        data={"username": "tester", "password": "secret"},
    )

    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith("/")


def test_perfil_requiere_login(client):
    respuesta = client.get("/perfil")

    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]


def test_perfil_muestra_usuario_y_formulario(client, login):
    login()

    html = client.get("/perfil").get_data(as_text=True)

    assert "Mi perfil" in html
    assert "tester" in html
    assert "Cambiar contraseña" in html
    assert 'data-toggle-password="new_password"' in html


def test_cambio_contrasena_rechaza_la_actual(client, login):
    login()

    html = client.post(
        "/perfil",
        data={
            "current_password": "incorrecta",
            "new_password": "nueva-clave",
            "confirm_password": "nueva-clave",
        },
        follow_redirects=True,
    ).get_data(as_text=True)

    assert "La contraseña actual no es correcta." in html
    client.post("/logout")
    assert client.post(
        "/login", data={"username": "tester", "password": "secret"}
    ).status_code == 302


def test_cambio_contrasena_ok(client, login):
    login()

    html = client.post(
        "/perfil",
        data={
            "current_password": "secret",
            "new_password": "nueva-clave",
            "confirm_password": "nueva-clave",
        },
        follow_redirects=True,
    ).get_data(as_text=True)

    assert "Contraseña actualizada." in html

    client.post("/logout")
    assert client.post(
        "/login", data={"username": "tester", "password": "nueva-clave"}
    ).status_code == 302

    client.post("/logout")
    assert client.post(
        "/login", data={"username": "tester", "password": "secret"}
    ).status_code == 200


def test_cambio_contrasena_valida_confirmacion(client, login):
    login()

    html = client.post(
        "/perfil",
        data={
            "current_password": "secret",
            "new_password": "nueva-clave",
            "confirm_password": "otra-clave",
        },
    ).get_data(as_text=True)

    assert "Las contraseñas nuevas no coinciden." in html


def test_navbar_tiene_menu_de_perfil(client, login):
    login()

    html = client.get("/").get_data(as_text=True)

    assert "Mi perfil" in html
    assert "Cambiar contraseña" in html
    assert "dropdown-item" in html


def _job_con_eventquery(
    *, created_at: datetime, period_end: datetime
) -> Job:
    job = Job(
        id=nuevo_uuid(),
        status="done",
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=period_end,
        created_at=created_at,
    )
    db.session.add(job)
    db.session.flush()
    db.session.add(
        JobSource(
            job_id=job.id,
            kind="eventquery",
            alias="eventquery",
            format="referencia",
            role="referencia",
            status="ok",
        )
    )
    return job


def _evento_publicado(
    *,
    event_time: str,
    latitude: float,
    longitude: float,
    depth_km: float,
    magnitude: float,
) -> dict:
    return {
        "source_id": "eventquery",
        "event_id": "eventquery:000134",
        "source_event_id": "",
        "raw_index": 134,
        "event_time": event_time,
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth_km,
        "magnitude": magnitude,
        "magnitude_type": "MLv",
    }


def _escribir_evento(job: Job, evento: dict) -> None:
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [evento],
    )


def test_alerta_datos_actualizados_en_globo_y_perfil(client, login):
    login()
    usuario = User.query.filter_by(username="tester").one()
    origen = _job_con_eventquery(
        created_at=datetime(2026, 12, 17, 17, 18, tzinfo=UTC),
        period_end=datetime(2026, 12, 17, 23, 59, 59, tzinfo=UTC),
    )
    posterior_igual = _job_con_eventquery(
        created_at=datetime(2026, 12, 21, 20, 15, tzinfo=UTC),
        period_end=datetime(2026, 12, 21, 23, 59, 59, tzinfo=UTC),
    )
    posterior_actualizado = _job_con_eventquery(
        created_at=datetime(2026, 12, 28, 14, 44, tzinfo=UTC),
        period_end=datetime(2026, 12, 28, 23, 59, 59, tzinfo=UTC),
    )
    evento_anterior = _evento_publicado(
        event_time="2026-12-04 20:40:53",
        latitude=-27.56,
        longitude=-71.85,
        depth_km=30.0,
        magnitude=3.5,
    )
    evento_nuevo = _evento_publicado(
        event_time="2026-12-04 20:40:57",
        latitude=-27.75,
        longitude=-71.36,
        depth_km=43.6,
        magnitude=3.4,
    )
    _escribir_evento(posterior_igual, evento_anterior)
    _escribir_evento(posterior_actualizado, evento_nuevo)

    solicitud = ReviewRequest(
        job_id=origen.id,
        source_id="eventquery",
        created_by_id=usuario.id,
        assigned_to_id=usuario.id,
        status="notificada",
        notified_at=datetime(2026, 12, 18, 20, 44, tzinfo=UTC),
        email_sent_at=datetime(2026, 12, 18, 20, 44, tzinfo=UTC),
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="eventquery",
            event_id="eventquery:000134",
            event_time="2026-12-04 20:40:53",
            latitude=-27.56,
            longitude=-71.85,
            depth_km=30.0,
            magnitude=3.5,
            magnitude_type="MLv",
            fila_catalogo=134,
            fila={},
        )
    )
    db.session.commit()

    alertas = review.alertas_perfil(usuario)
    assert len(alertas) == 1
    alerta = alertas[0]
    assert alerta["id"] == solicitud.id
    assert alerta["datos_cambiados"] is True
    assert alerta["eventos"] == 1
    assert alerta["eventos_cambiados"] == 1
    assert alerta["trabajo_actualizado_id"] == posterior_actualizado.id
    assert alerta["trabajos_actualizados"] == [
        posterior_actualizado.id
    ]
    campos = {cambio["campo"] for cambio in alerta["cambios"]}
    assert {"Hora", "Ubicación", "Profundidad", "Magnitud"} <= campos
    assert "20:40:53" in alerta["resumen_cambios"]
    assert "20:40:57" in alerta["resumen_cambios"]

    html_globo = client.get("/").get_data(as_text=True)
    texto_globo = " ".join(html_globo.split())
    assert "1 solicitud con datos actualizados" in texto_globo
    assert "⚠ Datos actualizados" in texto_globo
    assert posterior_actualizado.id[:8] in html_globo
    assert (
        "Hora: 2026-12-04 20:40:53 → 2026-12-04 20:40:57"
        in texto_globo
    )
    assert (
        'class="btn btn-danger btn-sm position-relative dropdown-toggle"'
        in html_globo
    )

    html_perfil = client.get("/perfil").get_data(as_text=True)
    texto_perfil = " ".join(html_perfil.split())
    assert "alert-danger" in html_perfil
    assert "⚠ Datos actualizados" in texto_perfil
    assert posterior_actualizado.id[:8] in html_perfil
    assert "Magnitud: 3.5 → 3.4" in texto_perfil

    html_solicitud = client.get(
        f"/revisiones/{solicitud.id}"
    ).get_data(as_text=True)
    texto_solicitud = " ".join(html_solicitud.split())
    assert (
        "Los datos del evento cambiaron en un trabajo posterior"
        in texto_solicitud
    )
    assert posterior_actualizado.id[:8] in html_solicitud
    assert "20:40:53" in html_solicitud
    assert "20:40:57" in html_solicitud

    # Si el trabajo más reciente vuelve a tener los datos de la solicitud,
    # la advertencia desaparece.
    _escribir_evento(posterior_actualizado, evento_anterior)
    alertas = review.alertas_perfil(usuario)
    assert alertas[0]["datos_cambiados"] is False
    html_globo = client.get("/").get_data(as_text=True)
    assert "Datos actualizados" not in html_globo
    assert (
        'class="btn btn-warning btn-sm position-relative dropdown-toggle"'
        in html_globo
    )
    html_solicitud = client.get(
        f"/revisiones/{solicitud.id}"
    ).get_data(as_text=True)
    assert (
        "Los datos del evento cambiaron en un trabajo posterior"
        not in html_solicitud
    )
