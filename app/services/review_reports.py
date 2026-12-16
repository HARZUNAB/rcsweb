"""Estado asíncrono y generación de solicitudes de revisión."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import redis
from flask import current_app

from ..domain.catalogs import canonical
from ..extensions import db
from ..models import Job, ReviewRequest, User
from ..security import tiene_permiso, tiene_rol
from . import indicios, plots, quality_tracking, review, review_drafts
from .audit import registrar
from .detail import leer_filas
from .results import cargar_indice
from .review_report import generar_docx, generar_pdf
from .traceability import registrar_historial_revision
from .workspace import ruta_workspace

log = logging.getLogger(__name__)

CLAVE_INFORME = "rcs:revision"
TTL_INFORME = 24 * 3600


def _redis():
    url = current_app.config.get(
        "CELERY_RESULT_BACKEND", "redis://redis:6379/1"
    )
    return redis.Redis.from_url(
        str(url),
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
    )


def clave_informe(report_id: str) -> str:
    return f"{CLAVE_INFORME}:{report_id}"


def guardar_estado(report_id: str, datos: dict) -> None:
    _redis().set(
        clave_informe(report_id),
        json.dumps(datos, ensure_ascii=False),
        ex=TTL_INFORME,
    )


def leer_estado(report_id: str) -> dict | None:
    try:
        texto = _redis().get(clave_informe(report_id))
    except redis.RedisError:
        return None
    if not texto:
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return None


def actualizar_estado(report_id: str, **cambios) -> None:
    estado = leer_estado(report_id)
    if estado is None:
        return
    estado.update(cambios)
    try:
        guardar_estado(report_id, estado)
    except redis.RedisError:
        log.warning("No se pudo actualizar el estado del informe %s", report_id)


def borrar_estado(report_id: str) -> None:
    try:
        _redis().delete(clave_informe(report_id))
    except redis.RedisError:
        pass


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _evento_canonico(workspace: Path, fuente: str) -> dict[str, dict]:
    return {
        _texto(evento.get("event_id")): evento
        for evento in canonical.leer_canonico(workspace, fuente)
    }


def _datos_evento(
    workspace: Path,
    job_id: str,
    fuente: str,
    fila: dict,
    canonico: dict,
    archivo: str,
    catalogo_filas: list[dict],
    base_url: str,
) -> dict:
    indice = int(fila["fila_catalogo"])
    clasificados, _perfil = plots.clasificar_eventos(
        "catalogos",
        archivo,
        catalogo_filas,
        indice,
        opcion=fuente,
    )
    clasificacion = clasificados[0] if clasificados else {}
    mapa = None
    try:
        resumen = plots.resumen_mapa(
            "catalogos",
            "Revisión · "
            + (fila.get("id_evento_fuente") or fila.get("evento") or ""),
            catalogo_filas,
            indice,
            archivo,
            job_id,
        )
        mapa = plots.generar_mapa(
            workspace,
            "catalogos",
            fuente,
            archivo,
            catalogo_filas,
            indice,
            resumen=resumen,
        )
    except Exception:  # noqa: BLE001 - el informe sigue sin ese mapa
        log.exception(
            "No se pudo generar el mapa del evento %s", fila.get("evento")
        )
    return {
        "fila": fila,
        "canonico": canonico,
        "clasificacion": clasificacion,
        "evidencia": indicios.leer_detalle(
            workspace, fuente, fila.get("evento", "")
        ),
        "mapa": mapa,
        "url": (
            f"{base_url}/jobs/{job_id}/resultados/catalogos/"
            f"{fuente}/{indice}#indicios-fases"
        ),
    }


def ejecutar(report_id: str) -> dict:
    estado = leer_estado(report_id)
    if estado is None:
        return {"estado": "inexistente"}
    bandeja = bool(estado.get("bandeja"))
    bandeja_job = estado.get("job_id")
    bandeja_user = estado.get("user_id")
    ruta: Path | None = None
    try:
        job_id = estado["job_id"]
        fuente = estado["fuente"]
        filas = estado.get("filas") or []
        assigned_to_id = estado.get("assigned_to_id")
        workspace = ruta_workspace(job_id)
        actualizar_estado(
            report_id,
            estado="generando",
            progreso=1,
            paso="Preparando los eventos…",
        )

        kind = str(estado.get("kind") or "solucion")
        job = db.session.get(Job, job_id)
        assigned = db.session.get(User, assigned_to_id)
        if job is None or assigned is None:
            raise RuntimeError("Trabajo o responsable no encontrado.")
        if kind in ("publicacion", "mixta"):
            permitido = tiene_permiso(
                assigned, "revisiones.responder"
            ) and (
                tiene_rol(assigned, "analista")
                or tiene_rol(assigned, "supervisor")
            )
        else:
            permitido = tiene_rol(assigned, "analista")
        if not permitido or not assigned.active:
            raise RuntimeError(
                "El responsable asignado no está activo o no tiene el rol."
            )

        info = (cargar_indice(workspace).get("catalogos") or {}).get(fuente)
        if not info or not info.get("archivo"):
            raise RuntimeError("No se encontró el catálogo de la fuente.")
        archivo = info["archivo"]
        leido = leer_filas(workspace, archivo)
        if leido is None:
            raise RuntimeError("No se pudo leer el catálogo.")
        _columnas, catalogo_filas = leido
        canonicos = _evento_canonico(workspace, fuente)
        base_url = _texto(estado.get("base_url"))

        eventos = []
        total = max(1, len(filas))
        for posicion, fila in enumerate(filas, start=1):
            if fila.get("fila_catalogo") in (None, ""):
                continue
            indice = int(fila["fila_catalogo"])
            if indice < 0 or indice >= len(catalogo_filas):
                continue
            eventos.append(
                _datos_evento(
                    workspace,
                    job_id,
                    fuente,
                    fila,
                    canonicos.get(_texto(fila.get("evento")), {}),
                    archivo,
                    catalogo_filas,
                    base_url,
                )
            )
            actualizar_estado(
                report_id,
                progreso=int(90 * posicion / total),
                paso=f"Mapa {posicion} de {len(filas)}",
            )
        if not eventos:
            raise RuntimeError("No se pudo preparar ningún evento.")

        formato = estado.get("formato", "pdf")
        carpeta = workspace / "revisiones"
        carpeta.mkdir(parents=True, exist_ok=True)
        extension = "pdf" if formato == "pdf" else "docx"
        ruta = carpeta / f"{report_id}.{extension}"
        aviso = ""
        elaborado = _texto(estado.get("notified_at"))
        if elaborado:
            try:
                elaborado = datetime.fromisoformat(elaborado).strftime(
                    "%Y-%m-%d %H:%M"
                )
            except ValueError:
                pass
        datos_informe = {
            "job_id": job_id,
            "source": fuente,
            "creado_por": (
                db.session.get(User, estado.get("user_id")).username
                if db.session.get(User, estado.get("user_id")) is not None
                else ""
            ),
            "asignado": assigned.username,
            "nota": estado.get("nota", ""),
            "elaborado": elaborado,
            "eventos": eventos,
        }
        actualizar_estado(
            report_id,
            progreso=92,
            paso=f"Construyendo {extension.upper()}…",
        )
        try:
            if formato == "pdf":
                generar_pdf(datos_informe, ruta)
            else:
                generar_docx(datos_informe, ruta)
        except Exception:  # noqa: BLE001 - respaldo DOCX
            if formato != "pdf":
                raise
            log.exception("No se pudo generar el PDF; se intenta DOCX")
            try:
                ruta.unlink(missing_ok=True)
            except OSError:
                pass
            extension = "docx"
            ruta = carpeta / f"{report_id}.docx"
            generar_docx(datos_informe, ruta)
            aviso = (
                "No se pudo generar el PDF. Se generó el informe en DOCX."
            )

        eventos_solicitud = []
        for evento in eventos:
            fila = evento["fila"]
            canonico = evento["canonico"] or {}
            eventos_solicitud.append(
                {
                    "evento": fila.get("evento"),
                    "id_evento_fuente": fila.get("id_evento_fuente", ""),
                    "fila_catalogo": fila.get("fila_catalogo"),
                    "fecha_hora": fila.get("fecha_hora", ""),
                    "latitude": canonico.get("latitude")
                    if canonico.get("latitude") is not None
                    else fila.get("latitud"),
                    "longitude": canonico.get("longitude")
                    if canonico.get("longitude") is not None
                    else fila.get("longitud"),
                    "depth_km": canonico.get("depth_km")
                    if canonico.get("depth_km") is not None
                    else fila.get("profundidad_km"),
                    "magnitude": canonico.get("magnitude")
                    if canonico.get("magnitude") is not None
                    else fila.get("magnitud"),
                    "magnitude_type": (
                        canonico.get("magnitude_type")
                        or ((canonico.get("raw") or {}).get("Tipo_mag."))
                        or ""
                    ),
                    "analista": fila.get("analista", ""),
                    "prioridad": fila.get("prioridad", ""),
                    "motivo": fila.get("motivo", ""),
                    "ondas": fila.get("ondas") or None,
                    "fila": fila,
                }
            )

        # Segunda validación: otro supervisor pudo crear una solicitud
        # mientras se generaba el PDF.
        conflictos = review.conflictos(
            job_id,
            fuente,
            [evento["evento"] for evento in eventos_solicitud],
        )
        if conflictos:
            detalle = "; ".join(
                f"{c['evento']} → solicitud #{c['solicitud_id']}"
                for c in conflictos
            )
            raise RuntimeError(
                "Los eventos ya están en revisión: " + detalle
            )

        solicitud = review.crear_solicitud(
            job_id=job_id,
            source_id=fuente,
            created_by_id=estado.get("user_id"),
            assigned_to_id=assigned_to_id,
            note=estado.get("nota", ""),
            notified_at=datetime.fromisoformat(estado["notified_at"]),
            eventos=eventos_solicitud,
            report_path=str(ruta.relative_to(workspace)),
            report_name=ruta.name,
            report_format=extension,
            kind=kind,
            status="borrador",
            email_skipped=False,
        )
        db.session.commit()
        actualizar_estado(
            report_id,
            estado="listo",
            progreso=100,
            paso="Borrador creado",
            formato=extension,
            aviso=aviso,
            request_id=solicitud.id,
            url_solicitud=f"{base_url}/revisiones/{solicitud.id}",
        )
        meta_creacion = {
            "job": job_id,
            "fuente": fuente,
            "eventos": len(eventos_solicitud),
            "formato": extension,
            "asignado": assigned_to_id,
            "estado": "borrador",
        }
        registrar(
            "revision.crear",
            f"review:{solicitud.id}",
            meta_creacion,
            user_id=estado.get("user_id"),
        )
        registrar_historial_revision(
            request_id=solicitud.id,
            action="revision.crear",
            job_id=job_id,
            source_id=fuente,
            status="borrador",
            meta=meta_creacion,
            actor_id=estado.get("user_id"),
        )
        try:
            quality_tracking.registrar_episodio_solicitud(solicitud)
        except Exception:  # noqa: BLE001 - el seguimiento no bloquea el alta
            db.session.rollback()
            log.exception(
                "No se pudo registrar el seguimiento de la solicitud %s",
                solicitud.id,
            )
        if bandeja and bandeja_job is not None and bandeja_user is not None:
            try:
                review_drafts.quitar_enviados(
                    bandeja_job, bandeja_user, report_id
                )
            except review_drafts.BandejaError:
                log.warning(
                    "No se pudo limpiar la bandeja del informe %s", report_id
                )
        return {"estado": "listo", "request_id": solicitud.id}
    except Exception as exc:  # noqa: BLE001 - el estado muestra el error
        db.session.rollback()
        if ruta is not None:
            try:
                ruta.unlink(missing_ok=True)
            except OSError:
                pass
        log.exception("Error al generar la solicitud %s", report_id)
        actualizar_estado(
            report_id,
            estado="error",
            progreso=0,
            paso="Error",
            error=str(exc),
        )
        if bandeja and bandeja_job is not None and bandeja_user is not None:
            try:
                review_drafts.restaurar(
                    bandeja_job, bandeja_user, report_id
                )
            except review_drafts.BandejaError:
                log.warning(
                    "No se pudo restaurar la bandeja del informe %s",
                    report_id,
                )
        return {"estado": "error", "error": str(exc)}


def _fila_evento(evento) -> dict:
    """Snapshot original del evento o reconstrucción mínima desde el modelo."""
    if evento.fila:
        return dict(evento.fila)
    return {
        "fuente": evento.source_id,
        "evento": evento.event_id,
        "id_evento_fuente": evento.source_event_id or "",
        "fila_catalogo": evento.fila_catalogo,
        "fecha_hora": evento.event_time or "",
        "latitud": evento.latitude,
        "longitud": evento.longitude,
        "profundidad_km": evento.depth_km,
        "magnitud": evento.magnitude,
        "magnitud_tipo": evento.magnitude_type or "",
        "analista": evento.analyst or "",
        "prioridad": evento.priority or "",
        "motivo": evento.motive or "",
        "ondas": evento.ondas,
    }


def regenerar_solicitud(
    solicitud: ReviewRequest,
    *,
    formato: str,
    assigned: User,
    nota: str,
    base_url: str = "",
) -> dict:
    """Regenera el informe de un borrador y devuelve el archivo resultante.

    El archivo anterior se conserva hasta que el nuevo se genera correctamente.
    El llamador actualiza la solicitud y confirma la transacción.
    """
    if not solicitud.events:
        raise RuntimeError("El borrador no tiene eventos.")
    formato = "docx" if str(formato).lower() == "docx" else "pdf"
    workspace = ruta_workspace(solicitud.job_id)
    indice = cargar_indice(workspace)
    catalogos = indice.get("catalogos") or {}
    canonicos: dict[str, dict[str, dict]] = {}
    archivos: dict[str, tuple[str, list[dict]]] = {}
    eventos = []
    sin_snapshot = False
    for evento in solicitud.events:
        if not evento.fila:
            sin_snapshot = True
        fila = _fila_evento(evento)
        fuente = _texto(fila.get("fuente") or evento.source_id)
        if not fuente:
            raise RuntimeError(
                f"No se pudo determinar la fuente del evento {evento.event_id}."
            )
        if solicitud.kind in ("solucion", "mixta"):
            cruce_actual = fila.get("cruce")
            if not isinstance(cruce_actual, dict):
                cruce_actual = {}
            if not cruce_actual.get("candidato"):
                atribucion = indicios.atribucion_eventquery(
                    workspace,
                    fuente,
                    {
                        "event_time": fila.get("fecha_hora"),
                        "latitude": fila.get("latitud"),
                        "longitude": fila.get("longitud"),
                        "depth_km": fila.get("profundidad_km"),
                        "magnitude": fila.get("magnitud"),
                    },
                )
                if atribucion is not None:
                    fila["cruce_eventquery"] = "con_cruce"
                    fila["cruce"] = atribucion
        if fuente not in archivos:
            info = catalogos.get(fuente)
            if not info or not info.get("archivo"):
                raise RuntimeError(
                    f"No se encontró el catálogo de la fuente {fuente}."
                )
            leido = leer_filas(workspace, info["archivo"])
            if leido is None:
                raise RuntimeError(
                    f"No se pudo leer el catálogo de la fuente {fuente}."
                )
            _columnas, filas_catalogo = leido
            archivos[fuente] = (info["archivo"], filas_catalogo)
        archivo, filas_catalogo = archivos[fuente]
        if fuente not in canonicos:
            canonicos[fuente] = _evento_canonico(workspace, fuente)
        indice_fila = fila.get("fila_catalogo")
        if indice_fila in (None, ""):
            raise RuntimeError(
                f"El evento {evento.event_id} no tiene fila de catálogo."
            )
        try:
            indice_fila = int(indice_fila)
        except (TypeError, ValueError):
            raise RuntimeError(
                f"La fila del evento {evento.event_id} no es válida."
            ) from None
        if indice_fila < 0 or indice_fila >= len(filas_catalogo):
            raise RuntimeError(
                f"La fila del evento {evento.event_id} no existe en el catálogo."
            )
        eventos.append(
            _datos_evento(
                workspace,
                solicitud.job_id,
                fuente,
                fila,
                canonicos[fuente].get(
                    _texto(fila.get("evento") or evento.event_id), {}
                ),
                archivo,
                filas_catalogo,
                base_url,
            )
        )
    if not eventos:
        raise RuntimeError("No se pudo preparar ningún evento.")
    elaborado = ""
    if solicitud.notified_at is not None:
        elaborado = solicitud.notified_at.strftime("%Y-%m-%d %H:%M")
    datos_informe = {
        "job_id": solicitud.job_id,
        "source": solicitud.source_id,
        "creado_por": (
            solicitud.created_by.username
            if solicitud.created_by is not None
            else ""
        ),
        "asignado": assigned.username,
        "nota": nota,
        "elaborado": elaborado,
        "eventos": eventos,
    }
    carpeta = workspace / "revisiones"
    carpeta.mkdir(parents=True, exist_ok=True)
    extension = formato
    temporal = carpeta / (
        f".tmp_{solicitud.id}_{uuid4().hex}.{extension}"
    )
    aviso = ""
    try:
        try:
            if extension == "pdf":
                generar_pdf(datos_informe, temporal)
            else:
                generar_docx(datos_informe, temporal)
        except Exception:  # noqa: BLE001 - respaldo DOCX
            if extension != "pdf":
                raise
            log.exception(
                "No se pudo regenerar el PDF de la solicitud %s; "
                "se intenta DOCX",
                solicitud.id,
            )
            temporal.unlink(missing_ok=True)
            extension = "docx"
            temporal = carpeta / (
                f".tmp_{solicitud.id}_{uuid4().hex}.docx"
            )
            generar_docx(datos_informe, temporal)
            aviso = "No se pudo generar el PDF. Se generó el informe en DOCX."
        final = carpeta / (
            f"borrador_{solicitud.id}_{uuid4().hex}.{extension}"
        )
        os.replace(temporal, final)
    except Exception:
        temporal.unlink(missing_ok=True)
        raise
    if sin_snapshot:
        aviso = (
            (aviso + " ") if aviso else ""
        ) + (
            "El borrador no tiene el snapshot completo; el informe se "
            "regeneró con los datos disponibles."
        )
    return {
        "path": str(final.relative_to(workspace)),
        "name": final.name,
        "format": extension,
        "aviso": aviso,
        "old_path": solicitud.report_path,
    }
