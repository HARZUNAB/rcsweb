"""Solicitudes de revisión con eventos y PDF adjunto."""

from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import and_, or_
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import (
    ESTADOS_REVISION,
    ReviewRequest,
    ReviewRequestHistory,
    User,
    utcnow,
)
from ..security import (
    alcance_total,
    permiso_requerido,
    puede_ver_trabajo,
    tiene_permiso,
    tiene_rol,
)
from ..services import (
    formatting,
    notifications,
    quality_stats,
    quality_tracking,
    review,
    review_reports,
    review_stats,
)
from ..services.analysts import usuarios_analistas_activos
from ..services.audit import registrar
from ..services.minas import mina_cercana
from ..services.traceability import registrar_historial_revision
from ..services.workspace import guardar_archivo_limitado, ruta_workspace

revisiones_bp = Blueprint("revisiones", __name__, url_prefix="/revisiones")

EVIDENCIA_EXTENSIONES = {
    "pdf",
    "png",
    "jpg",
    "jpeg",
    "webp",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "txt",
    "csv",
    "zip",
}

ESTADOS_ETIQUETA = {
    "borrador": "Borrador",
    "notificada": "Notificada",
    "en_proceso": "En proceso",
    "cerrada": "Cerrada",
}
ESTADOS_BADGE = {
    "borrador": "text-bg-info text-dark",
    "notificada": "text-bg-warning text-dark",
    "en_proceso": "text-bg-primary",
    "cerrada": "text-bg-success",
}

MARCAS_REVISION = {"1", "true", "on", "si", "sí"}


def _puede_ver(solicitud: ReviewRequest, usuario) -> bool:
    if not tiene_permiso(usuario, "revisiones.ver"):
        return False
    if alcance_total(usuario):
        return True
    if solicitud.status == "borrador":
        return solicitud.created_by_id == getattr(usuario, "id", None)
    return solicitud.assigned_to_id == getattr(usuario, "id", None)


def _puede_gestionar_borrador(solicitud: ReviewRequest) -> bool:
    if solicitud.status != "borrador":
        return False
    if alcance_total(current_user):
        return True
    return solicitud.created_by_id == getattr(current_user, "id", None)


def _puede_descartar_borrador(solicitud: ReviewRequest) -> bool:
    if not _puede_gestionar_borrador(solicitud):
        return False
    return (
        solicitud.created_by_id == getattr(current_user, "id", None)
        or tiene_permiso(current_user, "revisiones.eliminar")
    )


def _puede_notificar(solicitud: ReviewRequest) -> bool:
    """Notificación posterior de una solicitud ya enviada y no cerrada."""
    if solicitud.email_sent_at is not None:
        return False
    if solicitud.status not in {"notificada", "en_proceso"}:
        return False
    if not tiene_permiso(current_user, "revisiones.crear"):
        return False
    return (
        alcance_total(current_user)
        or solicitud.created_by_id == getattr(current_user, "id", None)
    )


def _puede_reabrir(solicitud: ReviewRequest) -> bool:
    """Reapertura controlada de una solicitud cerrada."""
    if not current_app.config.get("RCS_REABRIR_REVISIONES_ACTIVO", False):
        return False
    if solicitud.status != "cerrada":
        return False
    return tiene_rol(current_user, "admin") or tiene_rol(
        current_user, "supervisor"
    )


def _puede_editar_borrador(solicitud: ReviewRequest) -> bool:
    if solicitud.status != "borrador":
        return False
    if not tiene_permiso(current_user, "revisiones.crear"):
        return False
    return (
        alcance_total(current_user)
        or solicitud.created_by_id == getattr(current_user, "id", None)
    )


def _volver_notificacion(solicitud: ReviewRequest) -> str:
    return _volver(solicitud) + "#notificacion"


def _solicitud(request_id: int) -> ReviewRequest:
    solicitud = db.session.get(ReviewRequest, request_id)
    if solicitud is None:
        abort(404)
    if not _puede_ver(solicitud, current_user):
        abort(403)
    return solicitud


def _es_asignado(solicitud: ReviewRequest) -> bool:
    return solicitud.assigned_to_id == getattr(current_user, "id", None)


def _analistas() -> list[User]:
    return usuarios_analistas_activos()


def _volver(solicitud: ReviewRequest) -> str:
    return url_for("revisiones.detalle", request_id=solicitud.id)


def _url_actualizada_valida(url: str) -> bool:
    if not url or len(url) > 1000:
        return False
    partes = urlparse(url)
    return partes.scheme in {"http", "https"} and bool(partes.netloc)


def _guardar_evidencia(solicitud: ReviewRequest, archivo) -> dict | None:
    nombre_original = (getattr(archivo, "filename", "") or "").strip()
    if not nombre_original:
        return None
    nombre = secure_filename(nombre_original) or "evidencia"
    extension = Path(nombre).suffix.lower().lstrip(".")
    if extension not in EVIDENCIA_EXTENSIONES:
        raise ValueError(
            "Formato de evidencia no permitido. Use PDF, imágenes, "
            "DOC/DOCX, XLS/XLSX, TXT, CSV o ZIP."
        )
    max_mb = int(current_app.config.get("RCS_EVIDENCIA_MAX_MB", 20) or 20)
    max_bytes = max_mb * 1024 * 1024
    workspace = ruta_workspace(solicitud.job_id)
    carpeta = workspace / "revisiones" / "evidencia" / str(solicitud.id)
    destino = carpeta / f"{uuid4().hex[:12]}_{nombre}"
    try:
        tamano, sha256 = guardar_archivo_limitado(
            archivo, destino, max_bytes
        )
    except ValueError:
        raise ValueError(
            f"La evidencia supera el tamaño máximo de {max_mb} MB."
        ) from None
    return {
        "path": str(destino.relative_to(workspace)),
        "name": nombre_original,
        "size": tamano,
        "sha256": sha256,
    }


def _borrar_evidencia_cierre(
    solicitud: ReviewRequest, ruta_relativa: str | None
) -> bool:
    """Elimina solo la evidencia del cierre si está dentro de su carpeta."""
    if not ruta_relativa:
        return False
    workspace = ruta_workspace(solicitud.job_id).resolve()
    base = (
        workspace / "revisiones" / "evidencia" / str(solicitud.id)
    ).resolve()
    ruta = (workspace / str(ruta_relativa)).resolve()
    if not ruta.is_relative_to(base) or not ruta.is_file():
        return False
    ruta.unlink(missing_ok=True)
    return True


def _agrupar_por_trabajo(solicitudes) -> list[dict]:
    """Agrupa solicitudes por trabajo conservando el orden de la consulta."""
    por_trabajo: dict[str, list[ReviewRequest]] = {}
    for solicitud in solicitudes:
        por_trabajo.setdefault(solicitud.job_id, []).append(solicitud)
    grupos = []
    for job_id, lista in por_trabajo.items():
        por_estado = {estado: 0 for estado in ESTADOS_REVISION}
        activas = 0
        for solicitud in lista:
            if solicitud.status in por_estado:
                por_estado[solicitud.status] += 1
            if solicitud.status in review.ESTADOS_ACTIVOS:
                activas += 1
        grupos.append(
            {
                "job_id": job_id,
                "solicitudes": lista,
                "total": len(lista),
                "por_estado": por_estado,
                "activas": activas,
                "solo_cerradas": activas == 0,
            }
        )
    return grupos


@revisiones_bp.get("")
@login_required
@permiso_requerido("revisiones.ver")
def index():
    estado = request.args.get("estado", "").strip()
    if estado not in ESTADOS_REVISION:
        estado = ""
    try:
        analista_id = int(request.args.get("analista", ""))
    except (TypeError, ValueError):
        analista_id = None

    consulta = (
        db.select(ReviewRequest)
        .options(
            selectinload(ReviewRequest.events),
            joinedload(ReviewRequest.created_by),
            joinedload(ReviewRequest.assigned_to),
        )
        .order_by(
            ReviewRequest.notified_at.desc(), ReviewRequest.id.desc()
        )
    )
    ver_todas = alcance_total(current_user)
    if not ver_todas:
        consulta = consulta.where(
            or_(
                ReviewRequest.created_by_id == current_user.id,
                and_(
                    ReviewRequest.status != "borrador",
                    ReviewRequest.assigned_to_id == current_user.id,
                ),
            )
        )
    if estado:
        consulta = consulta.where(ReviewRequest.status == estado)
    if analista_id is not None:
        consulta = consulta.where(
            ReviewRequest.assigned_to_id == analista_id
        )
    solicitudes = db.session.execute(consulta).scalars().all()
    grupos = _agrupar_por_trabajo(solicitudes)
    notificables = {
        solicitud.id
        for solicitud in solicitudes
        if _puede_notificar(solicitud)
    }

    return render_template(
        "revisiones/index.html",
        solicitudes=solicitudes,
        grupos=grupos,
        estado=estado,
        analista_id=analista_id,
        analistas=_analistas(),
        estados=ESTADOS_REVISION,
        etiquetas_estado=ESTADOS_ETIQUETA,
        badges_estado=ESTADOS_BADGE,
        alcance_total=ver_todas,
        notificables=notificables,
        puede_estadisticas=tiene_rol(current_user, "supervisor"),
        puede_historial=tiene_rol(current_user, "supervisor"),
        puede_seguimiento=tiene_rol(current_user, "supervisor"),
    )


@revisiones_bp.get("/estadisticas")
@login_required
@permiso_requerido("revisiones.ver")
def estadisticas():
    """Panel de indicadores históricos de solicitudes de revisión."""
    if not tiene_rol(current_user, "supervisor"):
        abort(403)
    datos = review_stats.estadisticas(
        usuario=current_user,
        desde=request.args.get("desde", ""),
        hasta=request.args.get("hasta", ""),
        job_id=request.args.get("trabajo", ""),
        analista_id=review_stats.entero_o_none(
            request.args.get("analista")
        ),
        creador_id=review_stats.entero_o_none(
            request.args.get("creador")
        ),
        fuente=request.args.get("fuente", ""),
        kind=request.args.get("tipo", ""),
        estado=request.args.get("estado", ""),
        agrupacion=request.args.get("agrupacion", "mes"),
    )
    opciones = review_stats.opciones_filtros(current_user)
    return render_template(
        "revisiones/estadisticas.html",
        datos=datos,
        filtros=datos["filtros"],
        opciones=opciones,
        formato_duracion=review_stats.formatear_duracion,
    )


@revisiones_bp.get("/seguimiento")
@login_required
@permiso_requerido("revisiones.ver")
def seguimiento():
    """Panel histórico de seguimiento de calidad, solo para supervisores."""
    if not tiene_rol(current_user, "supervisor"):
        abort(403)
    datos = quality_stats.estadisticas(
        desde=request.args.get("desde", ""),
        hasta=request.args.get("hasta", ""),
        fuente=request.args.get("fuente", ""),
        analista=request.args.get("analista", ""),
        revisor=request.args.get("revisor", ""),
        estado=request.args.get("estado", ""),
        agrupacion=request.args.get("agrupacion", "mes"),
    )
    return render_template(
        "revisiones/seguimiento.html",
        datos=datos,
        filtros=datos["filtros"],
        opciones=quality_stats.opciones_filtros(),
        formato_duracion=review_stats.formatear_duracion,
    )


@revisiones_bp.get("/seguimiento/eventos")
@login_required
@permiso_requerido("revisiones.ver")
def seguimiento_eventos():
    """Trazabilidad de eventos filtrada por fecha del evento."""
    if not tiene_rol(current_user, "supervisor"):
        abort(403)
    try:
        page = max(1, int(request.args.get("pagina", "1")))
    except ValueError:
        page = 1
    datos = quality_tracking.listar_historias_eventos(
        page=page,
        per_page=20,
        desde=request.args.get("desde", ""),
        hasta=request.args.get("hasta", ""),
        estado=request.args.get("estado", ""),
        fuente=request.args.get("fuente", ""),
        analista=request.args.get("analista", ""),
        revisor=request.args.get("revisor", ""),
        q=request.args.get("q", ""),
    )
    return render_template(
        "revisiones/seguimiento_eventos.html",
        datos=datos,
        filtros=datos["filtros"],
        opciones=datos["opciones"],
    )


def _historial_solicitudes(solicitud_id: int | None = None):
    if not tiene_rol(current_user, "supervisor"):
        abort(403)
    accion = request.args.get("accion", "").strip()
    if solicitud_id is None:
        try:
            solicitud_id = int(request.args.get("solicitud", ""))
        except (TypeError, ValueError):
            solicitud_id = None
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    consulta = db.select(ReviewRequestHistory)
    if solicitud_id is not None:
        consulta = consulta.where(
            ReviewRequestHistory.request_id == solicitud_id
        )
    if accion:
        consulta = consulta.where(ReviewRequestHistory.action == accion)
    consulta = consulta.order_by(
        ReviewRequestHistory.created_at.desc(),
        ReviewRequestHistory.id.desc(),
    )
    paginacion = db.paginate(
        consulta, page=page, per_page=50, error_out=False
    )
    acciones = (
        db.session.execute(
            db.select(ReviewRequestHistory.action)
            .distinct()
            .order_by(ReviewRequestHistory.action)
        )
        .scalars()
        .all()
    )
    ids = {fila.request_id for fila in paginacion.items}
    solicitudes_presentes = set()
    if ids:
        solicitudes_presentes = set(
            db.session.execute(
                db.select(ReviewRequest.id).where(ReviewRequest.id.in_(ids))
            )
            .scalars()
            .all()
        )
    return render_template(
        "revisiones/history.html",
        paginacion=paginacion,
        acciones=acciones,
        accion=accion,
        solicitud_id=solicitud_id,
        solicitudes_presentes=solicitudes_presentes,
    )


@revisiones_bp.get("/historial")
@login_required
@permiso_requerido("revisiones.ver")
def historial():
    """Historial de negocio de solicitudes de revisión, visible a supervisores."""
    return _historial_solicitudes()


@revisiones_bp.get("/<int:request_id>/historial")
@login_required
@permiso_requerido("revisiones.ver")
def historial_solicitud(request_id: int):
    """Historial de una solicitud, incluso después de ser eliminada."""
    return _historial_solicitudes(request_id)


@revisiones_bp.get("/<int:request_id>")
@login_required
@permiso_requerido("revisiones.ver")
def detalle(request_id: int):
    solicitud = _solicitud(request_id)
    puede_responder = tiene_permiso(current_user, "revisiones.responder")
    gestion_borrador = _puede_gestionar_borrador(solicitud)
    puede_notificar = _puede_notificar(solicitud)
    puede_editar = _puede_editar_borrador(solicitud)
    minas_eventos = {
        evento.id: mina_cercana(
            evento.latitude, evento.longitude, evento.depth_km
        )
        for evento in solicitud.events
    }
    puede_historial = tiene_rol(current_user, "supervisor")
    seguimiento_eventos = (
        quality_tracking.seguimiento_solicitud(
            solicitud.id, job_id_actual=solicitud.job_id
        )
        if puede_historial
        else {}
    )
    actualizacion_solicitud = (
        review.actualizaciones_solicitud(solicitud)
        if solicitud.status in review.ESTADOS_ALERTA_PERFIL
        else {"datos_cambiados": False}
    )
    return render_template(
        "revisiones/detail.html",
        solicitud=solicitud,
        minas_eventos=minas_eventos,
        actualizacion_solicitud=actualizacion_solicitud,
        seguimiento_eventos=seguimiento_eventos,
        etiqueta_estado=ESTADOS_ETIQUETA.get(
            solicitud.status, solicitud.status
        ),
        badge_estado=ESTADOS_BADGE.get(
            solicitud.status, "text-bg-light text-dark"
        ),
        puede_enviar=(
            gestion_borrador
            and tiene_permiso(current_user, "revisiones.crear")
        ),
        puede_descartar=_puede_descartar_borrador(solicitud),
        puede_notificar=puede_notificar,
        puede_editar=puede_editar,
        responsables_edicion=(
            review.usuarios_respondedores() if puede_editar else []
        ),
        supervisores_copia=(
            review.supervisores_con_correo()
            if gestion_borrador or puede_notificar
            else []
        ),
        puede_aceptar=(
            puede_responder
            and _es_asignado(solicitud)
            and solicitud.status == "notificada"
        ),
        puede_cerrar=(
            puede_responder
            and _es_asignado(solicitud)
            and solicitud.status == "en_proceso"
        ),
        puede_reabrir=_puede_reabrir(solicitud),
        puede_descargar=bool(solicitud.report_path),
        puede_eliminar=tiene_permiso(
            current_user, "revisiones.eliminar"
        ),
        puede_ver_job=bool(
            solicitud.job is not None
            and puede_ver_trabajo(solicitud.job, current_user)
        ),
        puede_historial=puede_historial,
        formato=formatting,
    )


def _borrar_archivos(solicitud: ReviewRequest, request_id: int) -> None:
    workspace = ruta_workspace(solicitud.job_id)
    if solicitud.report_path:
        try:
            (workspace / solicitud.report_path).unlink(missing_ok=True)
        except OSError:
            current_app.logger.warning(
                "No se pudo borrar el informe %s", solicitud.report_path
            )
    try:
        shutil.rmtree(
            workspace / "revisiones" / "evidencia" / str(request_id),
            ignore_errors=True,
        )
    except OSError:
        current_app.logger.warning(
            "No se pudo borrar la evidencia de la solicitud %s", request_id
        )


@revisiones_bp.post("/<int:request_id>/enviar")
@login_required
@permiso_requerido("revisiones.ver")
def enviar(request_id: int):
    """Envía un borrador revisado y, si corresponde, notifica por correo."""
    solicitud = _solicitud(request_id)
    if not _puede_gestionar_borrador(solicitud):
        abort(403)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    if not solicitud.report_path:
        flash(
            "El borrador no tiene informe. No se puede enviar.",
            "danger",
        )
        return redirect(_volver(solicitud))
    if request.form.get("revisado") not in MARCAS_REVISION:
        flash(
            "Marque «He revisado el PDF» antes de enviar la solicitud.",
            "danger",
        )
        return redirect(_volver(solicitud))

    obligatoria = bool(
        current_app.config.get("RCS_NOTIFICACION_OBLIGATORIA", False)
    )
    notificar = (
        True
        if obligatoria
        else review.notificar_desde_formulario(
            request.form.get("notificar"),
            current_app.config.get(
                "RCS_NOTIFICAR_REVISION_DEFAULT", False
            ),
        )
    )
    copias, adjuntar_pdf, error_notificacion = review.leer_notificacion(
        request.form, notificar
    )
    if error_notificacion:
        flash(error_notificacion, "danger")
        return redirect(_volver(solicitud))

    if notificar:
        solicitud.email_cc = ", ".join(copias) or None
        solicitud.email_attach_report = bool(adjuntar_pdf)
        solicitud.email_skipped = False
        solicitud.email_error = None
        bcc_correo = str(getattr(current_user, "email", "") or "").strip()
        enviado = notifications.enviar_solicitud(
            solicitud,
            base_url=request.host_url.rstrip("/"),
            bcc=bcc_correo,
            sender_id=current_user.id,
        )
        if not enviado:
            meta_envio = {
                "ok": False,
                "destinatario": solicitud.email_to or "",
                "cc": solicitud.email_cc or "",
                "copia_oculta": bcc_correo,
                "adjunto": bool(solicitud.email_attach_report),
                "error": solicitud.email_error or "",
            }
            registrar(
                "revision.enviar",
                f"review:{solicitud.id}",
                meta_envio,
                user_id=current_user.id,
            )
            registrar_historial_revision(
                request_id=solicitud.id,
                action="revision.enviar",
                job_id=solicitud.job_id,
                source_id=solicitud.source_id,
                status=solicitud.status,
                meta=meta_envio,
            )
            flash(
                "No se pudo enviar el correo: "
                f"{solicitud.email_error or 'error desconocido'}. "
                "El borrador sigue disponible para reintentar.",
                "danger",
            )
            return redirect(_volver(solicitud))
        mensaje = (
            "Solicitud enviada y correo notificado a "
            f"{solicitud.email_to or 'el analista'}."
        )
    else:
        solicitud.email_to = None
        solicitud.email_cc = None
        solicitud.email_attach_report = False
        solicitud.email_skipped = True
        solicitud.email_error = None
        notifications.registrar_notificacion(
            solicitud,
            sender_id=current_user.id,
            status=notifications.NOTIFICACION_OMITIDA,
            attach_report=False,
            destinatarios=[],
        )
        bcc_correo = ""
        mensaje = "Solicitud enviada sin notificación por correo."

    solicitud.status = "notificada"
    solicitud.notified_at = utcnow()
    db.session.commit()
    meta_envio = {
        "ok": True,
        "notificado": notificar,
        "destinatario": solicitud.email_to or "",
        "cc": solicitud.email_cc or "",
        "copia_oculta": bcc_correo,
        "adjunto": bool(solicitud.email_attach_report),
        "estado": solicitud.status,
    }
    registrar(
        "revision.enviar",
        f"review:{solicitud.id}",
        meta_envio,
        user_id=current_user.id,
    )
    registrar_historial_revision(
        request_id=solicitud.id,
        action="revision.enviar",
        job_id=solicitud.job_id,
        source_id=solicitud.source_id,
        status=solicitud.status,
        meta=meta_envio,
    )
    flash(mensaje, "success")
    return redirect(_volver(solicitud))


@revisiones_bp.post("/<int:request_id>/editar")
@login_required
@permiso_requerido("revisiones.ver")
def editar(request_id: int):
    """Actualiza nota, formato y responsable de un borrador y regenera el PDF."""
    solicitud = _solicitud(request_id)
    if not _puede_editar_borrador(solicitud):
        abort(403)
    antes_edicion = {
        "nota": solicitud.note,
        "asignado": solicitud.assigned_to_id,
        "formato": solicitud.report_format,
    }

    formato = request.form.get("formato", "pdf").strip().lower()
    if formato not in ("pdf", "docx"):
        formato = "pdf"
    valor = request.form.get("asignado", "").strip()
    try:
        asignado = db.session.get(User, int(valor))
    except (TypeError, ValueError):
        asignado = None
    if (
        asignado is None
        or not asignado.active
        or not tiene_permiso(asignado, "revisiones.responder")
        or not (
            tiene_rol(asignado, "analista")
            or tiene_rol(asignado, "supervisor")
        )
    ):
        flash(
            "Seleccione un responsable activo con rol de analista o "
            "supervisor.",
            "danger",
        )
        return redirect(_volver(solicitud))
    nota = request.form.get("nota", "").strip()
    try:
        resultado = review_reports.regenerar_solicitud(
            solicitud,
            formato=formato,
            assigned=asignado,
            nota=nota,
            base_url=request.host_url.rstrip("/"),
        )
    except Exception as exc:  # noqa: BLE001 - se informa en el detalle
        current_app.logger.exception(
            "No se pudo regenerar el borrador %s", solicitud.id
        )
        flash(
            f"No se pudo regenerar el informe: {exc}",
            "danger",
        )
        return redirect(_volver(solicitud))

    anterior = solicitud.report_path
    solicitud.note = nota or None
    solicitud.assigned_to_id = asignado.id
    solicitud.report_path = resultado["path"]
    solicitud.report_name = resultado["name"]
    solicitud.report_format = resultado["format"]
    try:
        db.session.commit()
    except Exception:  # noqa: BLE001 - se conserva el borrador anterior
        db.session.rollback()
        try:
            (
                ruta_workspace(solicitud.job_id) / resultado["path"]
            ).unlink(missing_ok=True)
        except OSError:
            current_app.logger.warning(
                "No se pudo borrar el informe nuevo de la solicitud %s",
                solicitud.id,
            )
        current_app.logger.exception(
            "No se pudo guardar el borrador %s", solicitud.id
        )
        flash("No se pudo guardar el borrador editado.", "danger")
        return redirect(_volver(solicitud))

    if anterior and anterior != resultado["path"]:
        try:
            (ruta_workspace(solicitud.job_id) / anterior).unlink(
                missing_ok=True
            )
        except OSError:
            current_app.logger.warning(
                "No se pudo borrar el informe anterior %s", anterior
            )
    meta_edicion = {
        "job": solicitud.job_id,
        "formato": resultado["format"],
        "asignado": asignado.id,
        "nota": nota,
        "report": resultado["name"],
        "antes": antes_edicion,
    }
    registrar(
        "revision.editar",
        f"review:{solicitud.id}",
        meta_edicion,
        user_id=current_user.id,
    )
    registrar_historial_revision(
        request_id=solicitud.id,
        action="revision.editar",
        job_id=solicitud.job_id,
        source_id=solicitud.source_id,
        status=solicitud.status,
        meta=meta_edicion,
    )
    flash("Borrador actualizado y PDF regenerado.", "success")
    if resultado.get("aviso"):
        flash(resultado["aviso"], "warning")
    return redirect(_volver(solicitud))


@revisiones_bp.post("/<int:request_id>/notificar")
@login_required
@permiso_requerido("revisiones.ver")
def notificar(request_id: int):
    """Envía la notificación pendiente de una solicitud ya enviada."""
    solicitud = _solicitud(request_id)
    if not _puede_notificar(solicitud):
        abort(403)

    copias, adjuntar_pdf, error_notificacion = review.leer_notificacion(
        request.form, True
    )
    if error_notificacion:
        flash(error_notificacion, "danger")
        return redirect(_volver_notificacion(solicitud))

    solicitud.email_cc = ", ".join(copias) or None
    solicitud.email_attach_report = bool(adjuntar_pdf)
    solicitud.email_error = None
    bcc_correo = str(getattr(current_user, "email", "") or "").strip()
    enviado = notifications.enviar_solicitud(
        solicitud,
        base_url=request.host_url.rstrip("/"),
        bcc=bcc_correo,
        sender_id=current_user.id,
    )
    if not enviado:
        meta_notificacion = {
            "ok": False,
            "destinatario": solicitud.email_to or "",
            "cc": solicitud.email_cc or "",
            "copia_oculta": bcc_correo,
            "adjunto": bool(solicitud.email_attach_report),
            "error": solicitud.email_error or "",
        }
        registrar(
            "revision.notificar",
            f"review:{solicitud.id}",
            meta_notificacion,
            user_id=current_user.id,
        )
        registrar_historial_revision(
            request_id=solicitud.id,
            action="revision.notificar",
            job_id=solicitud.job_id,
            source_id=solicitud.source_id,
            status=solicitud.status,
            meta=meta_notificacion,
        )
        flash(
            "No se pudo enviar la notificación: "
            f"{solicitud.email_error or 'error desconocido'}. "
            "Puede reintentarlo desde esta misma solicitud.",
            "danger",
        )
        return redirect(_volver_notificacion(solicitud))

    solicitud.email_skipped = False
    db.session.commit()
    meta_notificacion = {
        "ok": True,
        "destinatario": solicitud.email_to or "",
        "cc": solicitud.email_cc or "",
        "copia_oculta": bcc_correo,
        "adjunto": bool(solicitud.email_attach_report),
        "estado": solicitud.status,
    }
    registrar(
        "revision.notificar",
        f"review:{solicitud.id}",
        meta_notificacion,
        user_id=current_user.id,
    )
    registrar_historial_revision(
        request_id=solicitud.id,
        action="revision.notificar",
        job_id=solicitud.job_id,
        source_id=solicitud.source_id,
        status=solicitud.status,
        meta=meta_notificacion,
    )
    flash(
        "Notificación enviada a "
        f"{solicitud.email_to or 'el analista'}.",
        "success",
    )
    return redirect(_volver_notificacion(solicitud))


@revisiones_bp.post("/<int:request_id>/descartar")
@login_required
@permiso_requerido("revisiones.ver")
def descartar(request_id: int):
    """Descarta un borrador y libera sus eventos."""
    solicitud = _solicitud(request_id)
    if not _puede_descartar_borrador(solicitud):
        abort(403)
    job_id = solicitud.job_id
    source_id = solicitud.source_id
    estado_previo = solicitud.status
    eventos = [evento.event_id for evento in solicitud.events]
    _borrar_archivos(solicitud, request_id)
    db.session.delete(solicitud)
    db.session.commit()
    meta_descarte = {
        "job": job_id,
        "fuente": source_id,
        "eventos": eventos,
    }
    registrar(
        "revision.descartar",
        f"review:{request_id}",
        meta_descarte,
        user_id=current_user.id,
    )
    registrar_historial_revision(
        request_id=request_id,
        action="revision.descartar",
        job_id=job_id,
        source_id=source_id,
        status=estado_previo,
        meta=meta_descarte,
    )
    flash(
        "Borrador descartado. Los eventos quedaron disponibles.",
        "success",
    )
    return redirect(url_for("revisiones.index"))


@revisiones_bp.post("/<int:request_id>/eliminar")
@login_required
@permiso_requerido("revisiones.eliminar")
def eliminar(request_id: int):
    """Elimina una solicitud, sus eventos y sus archivos asociados."""
    solicitud = _solicitud(request_id)
    job_id = solicitud.job_id
    source_id = solicitud.source_id
    estado_previo = solicitud.status
    eventos = [evento.event_id for evento in solicitud.events]
    _borrar_archivos(solicitud, request_id)
    db.session.delete(solicitud)
    db.session.commit()
    meta_eliminacion = {
        "job": job_id,
        "fuente": source_id,
        "eventos": eventos,
        "estado_previo": estado_previo,
    }
    registrar(
        "revision.eliminar",
        f"review:{request_id}",
        meta_eliminacion,
        user_id=current_user.id,
    )
    registrar_historial_revision(
        request_id=request_id,
        action="revision.eliminar",
        job_id=job_id,
        source_id=source_id,
        status=estado_previo,
        meta=meta_eliminacion,
    )
    flash(f"Solicitud #{request_id} eliminada.", "success")
    return redirect(url_for("revisiones.index"))


@revisiones_bp.get("/<int:request_id>/pdf")
@login_required
@permiso_requerido("revisiones.ver")
def pdf(request_id: int):
    solicitud = _solicitud(request_id)
    if not solicitud.report_path:
        abort(404)
    workspace = ruta_workspace(solicitud.job_id).resolve()
    ruta = (workspace / solicitud.report_path).resolve()
    if not ruta.is_file() or not ruta.is_relative_to(workspace):
        abort(404)
    return send_file(
        ruta,
        as_attachment=not bool(request.args.get("inline")),
        download_name=solicitud.report_name or Path(ruta).name,
        max_age=0,
    )


@revisiones_bp.post("/<int:request_id>/aceptar")
@login_required
@permiso_requerido("revisiones.responder")
def aceptar(request_id: int):
    solicitud = _solicitud(request_id)
    if not _es_asignado(solicitud):
        abort(403)
    if solicitud.status != "notificada":
        flash("La solicitud ya no está pendiente de aceptación.", "warning")
        return redirect(_volver(solicitud))
    solicitud.status = "en_proceso"
    solicitud.accepted_at = utcnow()
    db.session.commit()
    meta_aceptacion = {
        "job": solicitud.job_id,
        "analista": solicitud.assigned_to_id,
    }
    registrar(
        "revision.aceptar",
        f"review:{solicitud.id}",
        meta_aceptacion,
    )
    registrar_historial_revision(
        request_id=solicitud.id,
        action="revision.aceptar",
        job_id=solicitud.job_id,
        source_id=solicitud.source_id,
        status=solicitud.status,
        meta=meta_aceptacion,
    )
    flash("Solicitud aceptada. Ya está en proceso.", "success")
    return redirect(_volver(solicitud))


@revisiones_bp.get("/<int:request_id>/evidencia")
@login_required
@permiso_requerido("revisiones.ver")
def evidencia(request_id: int):
    solicitud = _solicitud(request_id)
    if not solicitud.evidence_path:
        abort(404)
    workspace = ruta_workspace(solicitud.job_id).resolve()
    ruta = (workspace / solicitud.evidence_path).resolve()
    if not ruta.is_file() or not ruta.is_relative_to(workspace):
        abort(404)
    return send_file(
        ruta,
        as_attachment=True,
        download_name=solicitud.evidence_name or Path(ruta).name,
        max_age=0,
    )


@revisiones_bp.post("/<int:request_id>/reabrir")
@login_required
@permiso_requerido("revisiones.responder")
def reabrir(request_id: int):
    """Reabre una solicitud cerrada por error, conservando el historial."""
    if not current_app.config.get("RCS_REABRIR_REVISIONES_ACTIVO", False):
        abort(404)
    solicitud = _solicitud(request_id)
    if not _puede_reabrir(solicitud):
        abort(403)
    motivo = request.form.get("motivo", "").strip()
    if not motivo:
        flash("Escriba el motivo de la reapertura.", "danger")
        return redirect(_volver(solicitud))
    if len(motivo) > 1000:
        flash(
            "El motivo de reapertura no puede superar 1000 caracteres.",
            "danger",
        )
        return redirect(_volver(solicitud))

    cerrada_en = solicitud.closed_at.isoformat() if solicitud.closed_at else ""
    evidencia_previa = {
        "path": solicitud.evidence_path or "",
        "name": solicitud.evidence_name or "",
        "size": solicitud.evidence_size,
        "sha256": solicitud.evidence_sha256 or "",
    }
    meta_reabrir = {
        "motivo": motivo,
        "estado_previo": solicitud.status,
        "cerrada_en": cerrada_en,
        "antecedentes_previos": solicitud.closing_note or "",
        "evidencia_previa": (
            evidencia_previa if evidencia_previa["path"] else None
        ),
        "eventos": [
            {
                "evento": evento.event_id,
                "parameters_changed": bool(evento.parameters_changed),
                "unpublished": bool(evento.unpublished),
                "updated_url": evento.updated_url or "",
                "observation": evento.observation or "",
            }
            for evento in solicitud.events
        ],
    }

    solicitud.status = "en_proceso"
    solicitud.closed_at = None
    solicitud.closing_note = None
    solicitud.evidence_path = None
    solicitud.evidence_name = None
    solicitud.evidence_size = None
    solicitud.evidence_sha256 = None
    solicitud.evidence_uploaded_at = None
    for evento in solicitud.events:
        evento.parameters_changed = False
        evento.unpublished = False
        evento.updated_url = None
        evento.observation = None

    try:
        db.session.commit()
    except Exception:  # noqa: BLE001 - no se pierde la solicitud cerrada
        db.session.rollback()
        flash("No se pudo reabrir la solicitud.", "danger")
        return redirect(_volver(solicitud))

    if evidencia_previa["path"]:
        _borrar_evidencia_cierre(solicitud, evidencia_previa["path"])
    registrar(
        "revision.reabrir",
        f"review:{solicitud.id}",
        meta_reabrir,
        user_id=current_user.id,
    )
    registrar_historial_revision(
        request_id=solicitud.id,
        action="revision.reabrir",
        job_id=solicitud.job_id,
        source_id=solicitud.source_id,
        status=solicitud.status,
        meta=meta_reabrir,
    )
    try:
        quality_tracking.actualizar_respuesta_solicitud(solicitud)
    except Exception:  # noqa: BLE001 - no bloquea la reapertura
        db.session.rollback()
        current_app.logger.exception(
            "No se pudo actualizar el seguimiento de la solicitud %s",
            solicitud.id,
        )
    flash(
        "Solicitud reabierta. Queda nuevamente En proceso y los datos del "
        "cierre fueron limpiados.",
        "success",
    )
    return redirect(_volver(solicitud))


@revisiones_bp.post("/<int:request_id>/cerrar")
@login_required
@permiso_requerido("revisiones.responder")
def cerrar(request_id: int):
    solicitud = _solicitud(request_id)
    if not _es_asignado(solicitud):
        abort(403)
    if solicitud.status != "en_proceso":
        flash("La solicitud debe estar en proceso para cerrarla.", "warning")
        return redirect(_volver(solicitud))
    antecedentes = request.form.get("antecedentes", "").strip()
    if not antecedentes:
        flash("Escriba los antecedentes de lo realizado.", "danger")
        return redirect(_volver(solicitud))

    cambios: dict[int, dict] = {}
    for evento in solicitud.events:
        marcado = request.form.get(f"cambio_{evento.id}") in {
            "1",
            "on",
            "true",
            "si",
            "sí",
        }
        despublicado = request.form.get(
            f"despublicado_{evento.id}"
        ) in {
            "1",
            "on",
            "true",
            "si",
            "sí",
        }
        url = request.form.get(f"url_{evento.id}", "").strip()
        observacion = request.form.get(
            f"observacion_{evento.id}", ""
        ).strip()
        if len(observacion) > 1000:
            flash(
                "La observación del evento "
                f"{evento.event_id} no puede superar 1000 caracteres.",
                "danger",
            )
            return redirect(_volver(solicitud))
        if url and not marcado:
            marcado = True
        if not marcado:
            url = ""
        if marcado and not despublicado and not _url_actualizada_valida(url):
            flash(
                "Indique una URL actualizada válida para el evento "
                f"{evento.event_id}.",
                "danger",
            )
            return redirect(_volver(solicitud))
        if url and not _url_actualizada_valida(url):
            flash(
                "La URL del evento "
                f"{evento.event_id} no es válida.",
                "danger",
            )
            return redirect(_volver(solicitud))
        cambios[evento.id] = {
            "parameters_changed": marcado,
            "unpublished": despublicado,
            "updated_url": url or None,
            "observation": observacion or None,
        }

    evidencia = None
    archivo = request.files.get("evidencia")
    if archivo is not None and (archivo.filename or "").strip():
        try:
            evidencia = _guardar_evidencia(solicitud, archivo)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(_volver(solicitud))

    solicitud.status = "cerrada"
    solicitud.closed_at = utcnow()
    solicitud.closing_note = antecedentes
    if evidencia:
        solicitud.evidence_path = evidencia["path"]
        solicitud.evidence_name = evidencia["name"]
        solicitud.evidence_size = evidencia["size"]
        solicitud.evidence_sha256 = evidencia["sha256"]
        solicitud.evidence_uploaded_at = utcnow()
    for evento in solicitud.events:
        cambio = cambios[evento.id]
        evento.parameters_changed = cambio["parameters_changed"]
        evento.unpublished = cambio["unpublished"]
        evento.updated_url = cambio["updated_url"]
        evento.observation = cambio["observation"]

    try:
        db.session.commit()
    except Exception:  # noqa: BLE001 - se conserva la solicitud abierta
        db.session.rollback()
        if evidencia:
            ruta = (
                ruta_workspace(solicitud.job_id) / evidencia["path"]
            ).resolve()
            ruta.unlink(missing_ok=True)
        flash("No se pudo cerrar la solicitud.", "danger")
        return redirect(_volver(solicitud))

    meta_cierre = {
        "job": solicitud.job_id,
        "analista": solicitud.assigned_to_id,
        "antecedentes": antecedentes,
        "evidencia": (
            {
                "nombre": evidencia["name"],
                "tamano": evidencia["size"],
                "sha256": evidencia["sha256"],
            }
            if evidencia
            else None
        ),
        "cambios": [
            {
                "evento": evento.event_id,
                "cambio_parametros": evento.parameters_changed,
                "despublicado": evento.unpublished,
                "url_actualizada": evento.updated_url,
                "observacion": evento.observation,
            }
            for evento in solicitud.events
        ],
    }
    registrar(
        "revision.cerrar",
        f"review:{solicitud.id}",
        meta_cierre,
    )
    registrar_historial_revision(
        request_id=solicitud.id,
        action="revision.cerrar",
        job_id=solicitud.job_id,
        source_id=solicitud.source_id,
        status=solicitud.status,
        meta=meta_cierre,
    )
    try:
        quality_tracking.actualizar_respuesta_solicitud(solicitud)
    except Exception:  # noqa: BLE001 - no bloquea el cierre
        db.session.rollback()
        current_app.logger.exception(
            "No se pudo actualizar el seguimiento de la solicitud %s",
            solicitud.id,
        )
    flash("Solicitud cerrada con los antecedentes registrados.", "success")
    return redirect(_volver(solicitud))
