"""Alta, seguimiento y descargas de trabajos."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required

from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import Job, JobArtifact
from ..security import (
    permiso_requerido,
    puede_ver_trabajo,
    tiene_permiso,
    tiene_rol,
)
from ..services import agencies, indicios, preference_changes, quality_tracking
from ..services.audit import registrar
from ..services.jobs import JobNoEliminable, eliminar_trabajo, puede_eliminar
from ..services.panels import datasets_disponibles
from ..services.results import cargar_indice
from ..services.source_status import validar_fuentes_directas
from ..services.workspace import (
    leer_log,
    ruta_workspace,
)

jobs_bp = Blueprint("jobs", __name__, url_prefix="/jobs")


def _job(job_id: str) -> Job:
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    if not puede_ver_trabajo(job, current_user):
        abort(403)
    return job


def _contexto_detalle(job: Job) -> dict:
    if job.status in ("done", "failed"):
        validar_fuentes_directas(job)
    workspace = ruta_workspace(job.id)
    indice = cargar_indice(workspace)
    codigos = set(indice.get("no_publicados", {})) | set(indice.get("no_actualizados", {}))
    referencia = fuentes_manifest.referencia()
    for clave in indice.get("repetidos", {}):
        if not (
            clave == referencia.id
            or clave.startswith(referencia.id + "_")
            or clave.startswith("publica")
        ):
            codigos.add(clave.split("_", 1)[0])
    fuentes = sorted(
        codigos,
        key=lambda codigo: (
            0 if codigo == fuentes_manifest.default_primary() else 1,
            codigo,
        ),
    )
    referencia_vacia = any(
        source.kind == referencia.id and source.status == "empty"
        for source in job.sources
    )
    resumen_indicios = indicios.leer_resumen(workspace)
    extras_cruce: list[dict] = []
    eventos_sin_cruce: list[dict] = []
    if resumen_indicios and tiene_permiso(current_user, "resultados.ver"):
        resumen_indicios = dict(resumen_indicios)
        resumen_indicios["total"] = indicios.resumen_visible(
            workspace,
            list((resumen_indicios.get("fuentes") or {}).keys()),
            current_user,
        )
        if tiene_permiso(current_user, "trabajos.todos"):
            datos_cruce = indicios.leer_detalle_cruce(workspace)
            extras = datos_cruce.get("extras") or {}
            sin_cruce = datos_cruce.get("sin_cruce") or {}
            extras_cruce = extras.get("grupos") or []
            eventos_sin_cruce = sin_cruce.get("eventos") or []
            resumen_indicios["total"]["coincidencias_extra"] = extras.get(
                "total", 0
            )
            resumen_indicios["total"]["referencias_sin_cruce"] = (
                sin_cruce.get("total", 0)
            )
    puede_seguimiento = tiene_rol(current_user, "supervisor")
    seguimiento_resumen = {"total": 0}
    seguimiento_muestra = {"items": []}
    if job.status == "done" and puede_seguimiento:
        seguimiento_muestra = (
            quality_tracking.listar_observaciones_trabajo(
                job.id, page=1, per_page=5
            )
        )
        seguimiento_resumen = seguimiento_muestra["resumen"]
    cambios_preferencia = {"total": 0, "cambios": [], "trabajo_anterior": None}
    if job.status == "done" and tiene_permiso(current_user, "resultados.ver"):
        cambios_preferencia = preference_changes.cambios_de_trabajo(
            job, current_user
        )
    return {
        "job": job,
        "indice": indice,
        "indicios": resumen_indicios,
        "extras_cruce": extras_cruce,
        "sin_cruce": eventos_sin_cruce,
        "log": leer_log(workspace, max_lineas=250),
        "artefactos": job.artifacts,
        "activo": job.activo,
        "etiquetas": fuentes_manifest.etiquetas(),
        "aliases": {source.kind: source.alias_mostrado for source in job.sources},
        "fuentes": fuentes,
        "referencia_vacia": referencia_vacia,
        "paneles": datasets_disponibles(workspace),
        "agencias_resumen": agencies.leer_resumen(workspace),
        "agencias_estado": agencies.leer_estado(workspace),
        "puede_seguimiento": puede_seguimiento,
        "seguimiento_resumen": seguimiento_resumen,
        "seguimiento_muestra": seguimiento_muestra,
        "cambios_preferencia": cambios_preferencia,
    }


@jobs_bp.get("/new")
@login_required
def nuevo_redirige():
    """La entrada por defecto es solicitar los catálogos al servidor."""
    return redirect(url_for("solicitudes.nueva"))


@jobs_bp.get("/<job_id>")
@login_required
@permiso_requerido("trabajos.ver")
def detalle(job_id: str):
    return render_template("jobs/detail.html", **_contexto_detalle(_job(job_id)))


@jobs_bp.get("/<job_id>/seguimiento")
@login_required
@permiso_requerido("trabajos.ver")
def seguimiento(job_id: str):
    """Listado completo de seguimiento de calidad de un trabajo."""
    job = _job(job_id)
    if not tiene_rol(current_user, "supervisor"):
        abort(403)
    try:
        page = max(1, int(request.args.get("pagina", "1")))
    except ValueError:
        page = 1
    datos = quality_tracking.listar_observaciones_trabajo(
        job.id,
        page=page,
        per_page=50,
        estado=request.args.get("estado", ""),
        fuente=request.args.get("fuente", ""),
        analista=request.args.get("analista", ""),
        revisor=request.args.get("revisor", ""),
        q=request.args.get("q", ""),
    )
    return render_template(
        "jobs/seguimiento.html",
        job=job,
        datos=datos,
        filtros=datos["filtros"],
        opciones=quality_tracking.opciones_filtros_trabajo(job.id),
    )


@jobs_bp.get("/<job_id>/estado")
@login_required
@permiso_requerido("trabajos.ver")
def estado(job_id: str):
    return render_template("jobs/_page.html", **_contexto_detalle(_job(job_id)))


@jobs_bp.post("/<job_id>/cancelar")
@login_required
@permiso_requerido("trabajos.cancelar")
def cancelar(job_id: str):
    job = _job(job_id)
    if job.status == "queued":
        job.status = "cancelled"
        job.current_step = "Cancelado"
        job.finished_at = datetime.now(UTC)
        db.session.commit()
        registrar("job.cancel", entity=job.id, meta={"estado_previo": "queued"})
        flash("Trabajo cancelado antes de comenzar.", "info")
    elif job.status == "running":
        job.status = "cancelling"
        job.current_step = "Cancelando…"
        db.session.commit()
        registrar("job.cancel", entity=job.id, meta={"estado_previo": "running"})
        flash("Se solicitó cancelar el trabajo.", "warning")
    else:
        flash("El trabajo ya terminó; no hay nada que cancelar.", "info")
    return redirect(url_for("jobs.detalle", job_id=job.id))


@jobs_bp.post("/<job_id>/eliminar")
@login_required
@permiso_requerido("trabajos.eliminar")
def eliminar(job_id: str):
    job = _job(job_id)
    if not puede_eliminar(job, current_user):
        abort(403)
    try:
        eliminar_trabajo(job, user_id=current_user.id)
    except JobNoEliminable as exc:
        flash(str(exc), "warning")
        return redirect(url_for("jobs.detalle", job_id=job.id))
    flash("Trabajo eliminado junto con sus resultados y archivos.", "success")
    return redirect(url_for("dashboard.index"))


@jobs_bp.get("/<job_id>/descargas")
@login_required
@permiso_requerido("trabajos.descargar")
def descargas(job_id: str):
    job = _job(job_id)
    grupos = {
        "resultado": [a for a in job.artifacts if a.tipo == "resultado"],
        "entregable": [a for a in job.artifacts if a.tipo == "entregable"],
        "catalogo": [a for a in job.artifacts if a.tipo == "catalogo"],
    }
    return render_template(
        "jobs/downloads.html",
        job=job,
        grupos=grupos,
        indice=cargar_indice(ruta_workspace(job.id)),
        etiquetas=fuentes_manifest.etiquetas(),
        aliases={source.kind: source.alias_mostrado for source in job.sources},
    )


@jobs_bp.get("/<job_id>/descargar/<int:artifact_id>")
@login_required
@permiso_requerido("trabajos.descargar")
def descargar(job_id: str, artifact_id: int):
    job = _job(job_id)
    artefacto = db.session.get(JobArtifact, artifact_id)
    if artefacto is None or artefacto.job_id != job.id:
        abort(404)

    workspace = ruta_workspace(job.id).resolve()
    ruta = (workspace / artefacto.ruta).resolve()
    if not ruta.is_file() or not ruta.is_relative_to(workspace):
        abort(404)

    registrar(
        "download",
        entity=artefacto.ruta,
        meta={"job": job.id, "bytes": artefacto.size},
    )
    return send_file(
        ruta,
        as_attachment=True,
        download_name=Path(artefacto.ruta).name,
        mimetype=artefacto.mime or "application/octet-stream",
    )
