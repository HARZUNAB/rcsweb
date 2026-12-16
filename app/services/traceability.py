"""Registro de trazabilidad de negocio para usuarios y solicitudes."""

from __future__ import annotations

from flask import has_request_context
from flask_login import current_user

from ..extensions import db
from ..models import ReviewRequestHistory, User, UserHistory
from ..security import roles_de_usuario


def _origen_actual() -> str:
    return "web" if has_request_context() else "cli"


def _actor_actual(actor_id: int | None, actor_username: str | None):
    if actor_id is not None or actor_username is not None:
        if actor_id is not None and actor_username is None:
            actor = db.session.get(User, actor_id)
            actor_username = actor.username if actor is not None else None
        return actor_id, actor_username
    if has_request_context():
        if current_user and current_user.is_authenticated:
            return current_user.id, current_user.username
        return None, None
    return None, None


def snapshot_usuario(usuario: User) -> dict:
    """Estado no sensible de una cuenta para comparar cambios."""
    return {
        "id": usuario.id,
        "username": usuario.username,
        "roles": list(roles_de_usuario(usuario)),
        "activo": bool(usuario.active),
        "codigo_analista": usuario.analyst_code,
        "alias": usuario.analyst_aliases,
        "correo": usuario.email,
    }


def _meta_usuario(usuario: User, extra: dict | None = None) -> dict:
    datos = {
        "roles": list(roles_de_usuario(usuario)),
        "activo": bool(usuario.active),
        "codigo_analista": usuario.analyst_code,
        "alias": usuario.analyst_aliases,
        "correo": usuario.email,
        "origen": _origen_actual(),
    }
    if extra:
        datos.update(extra)
    return datos


def registrar_historial_usuario(
    usuario: User,
    action: str,
    meta: dict | None = None,
    *,
    user_id: int | None = None,
    actor_id: int | None = None,
    actor_username: str | None = None,
    commit: bool = True,
) -> None:
    """Agrega una entrada al historial de usuarios sin romper la operación."""
    try:
        actor_id, actor_username = _actor_actual(actor_id, actor_username)
        db.session.add(
            UserHistory(
                user_id=user_id if user_id is not None else usuario.id,
                username=usuario.username,
                action=action,
                actor_id=actor_id,
                actor_username=actor_username,
                meta=meta or _meta_usuario(usuario),
            )
        )
        if commit:
            db.session.commit()
    except Exception:  # noqa: BLE001 - la trazabilidad no debe tumbar la acción
        db.session.rollback()


def registrar_historial_revision(
    *,
    request_id: int,
    action: str,
    job_id: str | None = None,
    source_id: str | None = None,
    status: str | None = None,
    meta: dict | None = None,
    actor_id: int | None = None,
    actor_username: str | None = None,
    commit: bool = True,
) -> None:
    """Agrega una entrada al historial de solicitudes de revisión."""
    try:
        actor_id, actor_username = _actor_actual(actor_id, actor_username)
        db.session.add(
            ReviewRequestHistory(
                request_id=request_id,
                job_id=job_id,
                source_id=source_id,
                action=action,
                status=status,
                actor_id=actor_id,
                actor_username=actor_username,
                meta=meta or {},
            )
        )
        if commit:
            db.session.commit()
    except Exception:  # noqa: BLE001 - la trazabilidad no debe tumbar la acción
        db.session.rollback()


def registrar_snapshot_usuario(
    usuario: User,
    action: str,
    *,
    antes: dict | None = None,
    extra: dict | None = None,
    user_id: int | None = None,
    actor_id: int | None = None,
    actor_username: str | None = None,
) -> None:
    """Registra una acción de usuario con el estado resultante y opcional previo."""
    despues = snapshot_usuario(usuario)
    datos = dict(extra or {})
    datos.update(
        {
            "roles": despues["roles"],
            "activo": despues["activo"],
            "codigo_analista": despues["codigo_analista"],
            "alias": despues["alias"],
            "correo": despues["correo"],
            "origen": _origen_actual(),
            "despues": despues,
        }
    )
    if antes is not None:
        datos["antes"] = antes
    registrar_historial_usuario(
        usuario,
        action,
        meta=datos,
        user_id=user_id,
        actor_id=actor_id,
        actor_username=actor_username,
    )
