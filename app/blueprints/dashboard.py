"""Panel principal."""

from __future__ import annotations

from flask import Blueprint, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import CatalogRequest, Job, User
from ..security import alcance_total, permiso_requerido, tiene_rol
from ..services.acquisition import reconciliar_solicitudes_estancadas

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
@login_required
@permiso_requerido("trabajos.ver")
def index():
    # Un analista o una consulta solo ven sus propios trabajos; el
    # administrador y el supervisor ven todo el sistema.
    ver_todos = alcance_total(current_user)
    puede_filtrar_creador = tiene_rol(
        current_user, "supervisor", "observador"
    )
    creador_id = None
    creadores = []
    if puede_filtrar_creador and ver_todos:
        creadores = (
            db.session.execute(
                db.select(User)
                .join(Job, Job.created_by_id == User.id)
                .distinct()
                .order_by(User.username)
            )
            .scalars()
            .all()
        )
        valor = request.args.get("creador", "").strip()
        try:
            creador_id = int(valor) if valor else None
        except ValueError:
            creador_id = None
        if creador_id is not None and creador_id not in {
            usuario.id for usuario in creadores
        }:
            creador_id = None

    consulta = db.select(Job).order_by(Job.created_at.desc()).limit(10)
    consulta_estado = db.select(Job.status, func.count(Job.id)).group_by(Job.status)
    if not ver_todos:
        filtro_creador = current_user.id
    else:
        filtro_creador = creador_id
    if filtro_creador is not None:
        consulta = consulta.where(Job.created_by_id == filtro_creador)
        consulta_estado = consulta_estado.where(
            Job.created_by_id == filtro_creador
        )
    trabajos = db.session.execute(consulta).scalars().all()
    por_estado = dict(db.session.execute(consulta_estado).all())

    stats = {
        "total": sum(por_estado.values()),
        "en_cola": por_estado.get("queued", 0),
        "en_curso": por_estado.get("running", 0),
        "terminados": por_estado.get("done", 0),
        "fallidos": por_estado.get("failed", 0),
    }

    reconciliar_solicitudes_estancadas()

    consulta_descargas = (
        db.select(CatalogRequest)
        .options(selectinload(CatalogRequest.requested_by))
        .where(
            CatalogRequest.status.in_(
                ("queued", "running", "failed", "partial")
            )
        )
        .order_by(CatalogRequest.created_at.desc())
        .limit(10)
    )
    if not ver_todos:
        consulta_descargas = consulta_descargas.where(
            CatalogRequest.requested_by_id == current_user.id
        )
    elif creador_id is not None:
        consulta_descargas = consulta_descargas.where(
            CatalogRequest.requested_by_id == creador_id
        )
    descargas = db.session.execute(consulta_descargas).scalars().all()
    ids = [descarga.id for descarga in descargas]
    con_job = set()
    if ids:
        con_job = set(
            db.session.execute(
                db.select(Job.catalog_request_id).where(
                    Job.catalog_request_id.in_(ids)
                )
            ).scalars()
        )
    descargas = [
        descarga for descarga in descargas if descarga.id not in con_job
    ]

    return render_template(
        "dashboard/index.html",
        trabajos=trabajos,
        stats=stats,
        descargas=descargas,
        creadores=creadores,
        creador_id=creador_id,
        puede_filtrar_creador=puede_filtrar_creador,
    )
