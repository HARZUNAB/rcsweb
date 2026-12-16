"""Pruebas de trazabilidad separada de usuarios y solicitudes."""

from __future__ import annotations

from datetime import UTC, datetime

from app.extensions import db
from app.models import (
    Job,
    ReviewRequest,
    ReviewRequestEvent,
    ReviewRequestHistory,
    User,
    UserHistory,
    UserRole,
    nuevo_uuid,
    utcnow,
)
from app.services.workspace import crear_workspace


def _login(client, username: str, password: str = "secret"):
    client.post("/logout")
    respuesta = client.post(
        "/login",
        data={"username": username, "password": password},
    )
    assert respuesta.status_code == 302


def _usuario(
    username: str,
    role: str,
    *extra_roles: str,
    email: str | None = None,
) -> User:
    usuario = User(
        username=username,
        role=role,
        analyst_code=username[:12],
        email=email,
    )
    usuario.set_password("secret")
    usuario.roles.extend(UserRole(role=rol) for rol in extra_roles)
    db.session.add(usuario)
    db.session.commit()
    return usuario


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


def _acciones_usuario(user_id: int) -> list[str]:
    return list(
        db.session.execute(
            db.select(UserHistory.action)
            .where(UserHistory.user_id == user_id)
            .order_by(UserHistory.id)
        )
        .scalars()
        .all()
    )


def _acciones_revision(request_id: int) -> list[str]:
    return list(
        db.session.execute(
            db.select(ReviewRequestHistory.action)
            .where(ReviewRequestHistory.request_id == request_id)
            .order_by(ReviewRequestHistory.id)
        )
        .scalars()
        .all()
    )


def test_historial_de_usuario_registra_cambios_y_es_solo_admin(
    app, client, login
):
    _usuario("supervisor", "supervisor")
    login()
    respuesta = client.post(
        "/admin/usuarios/crear",
        data={
            "username": "historico",
            "password": "secreto123",
            "confirm_password": "secreto123",
            "role": ["analista"],
            "analyst_code": "hist",
            "analyst_aliases": "Hist, Histo",
            "email": "historico@example.org",
            "active": "y",
        },
    )
    assert respuesta.status_code == 302
    objetivo = db.session.execute(
        db.select(User).filter_by(username="historico")
    ).scalar_one()
    assert _acciones_usuario(objetivo.id) == ["user.create"]

    respuesta = client.post(
        f"/admin/usuarios/{objetivo.id}/rol",
        data={
            "role": ["analista", "supervisor"],
            "analyst_code": "hist",
            "analyst_aliases": "Hist, Histo",
            "email": "historico@example.org",
            "active": "y",
        },
    )
    assert respuesta.status_code == 302
    respuesta = client.post(
        f"/admin/usuarios/{objetivo.id}/password",
        data={
            "new_password": "nuevo12345",
            "confirm_password": "nuevo12345",
        },
    )
    assert respuesta.status_code == 302

    acciones = _acciones_usuario(objetivo.id)
    assert acciones == [
        "user.create",
        "user.update",
        "user.password_reset",
    ]
    update = db.session.execute(
        db.select(UserHistory).filter_by(
            user_id=objetivo.id, action="user.update"
        )
    ).scalar_one()
    assert update.username == "historico"
    assert update.actor_username == "tester"
    assert update.meta["antes"]["roles"] == ["analista"]
    assert set(update.meta["despues"]["roles"]) == {
        "analista",
        "supervisor",
    }
    assert "secreto123" not in str(update.meta)
    assert "nuevo12345" not in str(update.meta)

    html = client.get(f"/admin/usuarios/{objetivo.id}/historial").get_data(
        as_text=True
    )
    assert "user.create" in html
    assert "user.update" in html
    assert "user.password_reset" in html

    _login(client, "supervisor")
    assert (
        client.get(f"/admin/usuarios/{objetivo.id}/historial").status_code
        == 403
    )
    _login(client, "historico", "nuevo12345")
    assert (
        client.get(f"/admin/usuarios/{objetivo.id}/historial").status_code
        == 403
    )


def test_roles_compuestos_controlan_auditoria_e_historiales(app, client):
    _usuario("admin-sup", "admin", "supervisor")
    admin_solo = User.query.filter_by(username="tester").one()
    supervisor = _usuario("sup-analista", "supervisor", "analista")
    _usuario("analista-solo", "analista")

    _login(client, "admin-sup")
    assert client.get("/admin/auditoria").status_code == 200
    assert (
        client.get(
            f"/admin/usuarios/{admin_solo.id}/historial"
        ).status_code
        == 200
    )
    assert client.get("/revisiones/historial").status_code == 200

    _login(client, "tester")
    assert client.get("/admin/auditoria").status_code == 200
    assert client.get("/revisiones/historial").status_code == 403

    _login(client, supervisor.username)
    assert client.get("/admin/auditoria").status_code == 403
    assert (
        client.get(
            f"/admin/usuarios/{admin_solo.id}/historial"
        ).status_code
        == 403
    )
    assert client.get("/revisiones/historial").status_code == 200

    _login(client, "analista-solo")
    assert client.get("/admin/auditoria").status_code == 403
    assert client.get("/revisiones/historial").status_code == 403


def test_historial_de_revision_sobrevive_a_la_eliminacion(app, client):
    admin = User.query.filter_by(username="tester").one()
    analista = _usuario("analista-rev", "analista")
    _usuario("supervisor-rev", "supervisor")
    solicitud, _reporte = _borrador(admin, analista)
    request_id = solicitud.id

    _login(client, "tester")
    assert (
        client.post(
            f"/revisiones/{request_id}/enviar",
            data={"revisado": "1", "notificar": "0"},
        ).status_code
        == 302
    )
    _login(client, analista.username)
    assert client.post(f"/revisiones/{request_id}/aceptar").status_code == 302

    _login(client, "tester")
    assert client.post(f"/revisiones/{request_id}/eliminar").status_code == 302
    assert db.session.get(ReviewRequest, request_id) is None
    assert _acciones_revision(request_id) == [
        "revision.enviar",
        "revision.aceptar",
        "revision.eliminar",
    ]
    registro_eliminar = db.session.execute(
        db.select(ReviewRequestHistory).filter_by(
            request_id=request_id, action="revision.eliminar"
        )
    ).scalar_one()
    assert registro_eliminar.actor_username == "tester"
    assert registro_eliminar.job_id == solicitud.job_id

    _login(client, "tester")
    assert client.get("/revisiones/historial").status_code == 403
    assert client.get(f"/revisiones/{request_id}/historial").status_code == 403

    _login(client, "analista-rev")
    assert client.get("/revisiones/historial").status_code == 403

    _login(client, "supervisor-rev")
    html = client.get("/revisiones/historial").get_data(as_text=True)
    assert f"#{request_id}" in html
    assert "revision.eliminar" in html
    assert "eliminada" in html
    detalle = client.get(f"/revisiones/{request_id}/historial")
    assert detalle.status_code == 200
    assert "revision.aceptar" in detalle.get_data(as_text=True)
