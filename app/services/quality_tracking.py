"""Seguimiento de calidad: casos persistentes y episodios de revisión."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from sqlalchemy import select

from ..domain.catalogs import canonical
from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import (
    EventCase,
    EventCaseEpisode,
    EventCaseObservation,
    ReviewRequest,
    ReviewRequestEvent,
    utcnow,
)
from .workspace import ruta_workspace

LOG = logging.getLogger(__name__)

ESTADO_CASO_ABIERTO = "abierto"
ESTADO_CASO_PENDIENTE = "pendiente_verificacion"
ESTADO_CASO_CONFIRMADO = "confirmado"
ESTADO_CASO_DISCREPANCIA = "discrepancia"

ESTADO_EPISODIO_ABIERTO = "abierto"
ESTADO_EPISODIO_PENDIENTE = "pendiente_verificacion"
ESTADO_EPISODIO_CONFIRMADO = "confirmado"
ESTADO_EPISODIO_DISCREPANCIA = "discrepancia"
ESTADO_EPISODIO_NO_VERIFICABLE = "no_verificable"


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _flotante(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _primer_valor(*valores):
    for valor in valores:
        if valor not in (None, ""):
            return valor
    return None


def _resumen_cruce(fila: dict | None) -> dict | None:
    if not isinstance(fila, dict):
        return None
    cruce = fila.get("cruce")
    if not isinstance(cruce, dict):
        return None
    candidato = cruce.get("candidato")
    if not isinstance(candidato, dict):
        return None
    return {
        "candidato": {
            "fuente": _texto(
                candidato.get("fuente") or candidato.get("source_id")
            ),
            "evento_local": _texto(
                candidato.get("evento_local") or candidato.get("event_id")
            ),
            "fila_local": candidato.get("fila_local"),
            "fecha_local": _texto(candidato.get("fecha_local")),
            "analista": _texto(candidato.get("analista")),
        }
    }


def snapshot_review_event(evento: ReviewRequestEvent) -> dict:
    """Snapshot JSON-serializable del evento revisado."""
    fila = evento.fila if isinstance(evento.fila, dict) else {}
    aproximar = lambda valor: round(float(valor), 3)  # noqa: E731
    latitud = _flotante(_primer_valor(evento.latitude, fila.get("latitud")))
    longitud = _flotante(
        _primer_valor(evento.longitude, fila.get("longitud"))
    )
    profundidad = _flotante(
        _primer_valor(evento.depth_km, fila.get("profundidad_km"))
    )
    magnitud = _flotante(
        _primer_valor(evento.magnitude, fila.get("magnitud"))
    )
    return {
        "source_id": _texto(evento.source_id),
        "event_id": _texto(evento.event_id),
        "source_event_id": _texto(
            _primer_valor(
                evento.source_event_id, fila.get("id_evento_fuente")
            )
        ),
        "event_time": _texto(
            _primer_valor(evento.event_time, fila.get("fecha_hora"))
        ),
        "latitude": aproximar(latitud) if latitud is not None else None,
        "longitude": aproximar(longitud) if longitud is not None else None,
        "depth_km": (
            aproximar(profundidad) if profundidad is not None else None
        ),
        "magnitude": (
            aproximar(magnitud) if magnitud is not None else None
        ),
        "magnitude_type": _texto(
            _primer_valor(
                evento.magnitude_type,
                fila.get("magnitud_tipo"),
                fila.get("magnitude_type"),
            )
        ),
        "analyst": _texto(
            _primer_valor(evento.analyst, fila.get("analista"))
        ),
        "fila_catalogo": _primer_valor(
            evento.fila_catalogo, fila.get("fila_catalogo")
        ),
        "cruce": _resumen_cruce(fila),
    }


def fingerprint_evento(snapshot: dict) -> str:
    """Huella estable del snapshot publicado para casos sin vínculo local."""
    base = {
        "source_id": snapshot.get("source_id") or "",
        "event_time": snapshot.get("event_time") or "",
        "latitude": snapshot.get("latitude"),
        "longitude": snapshot.get("longitude"),
        "depth_km": snapshot.get("depth_km"),
        "magnitude": snapshot.get("magnitude"),
        "magnitude_type": snapshot.get("magnitude_type") or "",
    }
    texto = json.dumps(
        base, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _candidato_local(
    fila: dict | None, snapshot: dict | None = None
) -> tuple[str, str]:
    candidato = None
    if isinstance(fila, dict):
        cruce = fila.get("cruce")
        if isinstance(cruce, dict):
            candidato = cruce.get("candidato")
    if not isinstance(candidato, dict) and isinstance(snapshot, dict):
        cruce = snapshot.get("cruce")
        if isinstance(cruce, dict):
            candidato = cruce.get("candidato")
    if not isinstance(candidato, dict):
        return "", ""
    fuente = _texto(
        candidato.get("fuente") or candidato.get("source_id")
    )
    evento_local = _texto(
        candidato.get("evento_local") or candidato.get("event_id")
    )
    return fuente, evento_local


def _source_event_id_local(
    workspace: Path | None, fuente: str, evento_local: str
) -> str:
    if not workspace or not fuente or not evento_local:
        return ""
    try:
        eventos = canonical.leer_canonico_eventos(
            workspace, fuente, [evento_local]
        )
    except Exception:  # noqa: BLE001 - el workspace puede faltar
        return ""
    if not eventos:
        return ""
    return _texto(eventos[0].get("source_event_id"))


def resolver_identidad_local(
    workspace: Path | None,
    snapshot: dict,
    fila: dict | None = None,
) -> tuple[str | None, str | None]:
    """Devuelve (fuente_local, source_event_id) cuando se puede resolver."""
    source_id = _texto(snapshot.get("source_id"))
    definicion = fuentes_manifest.por_id(source_id) if source_id else None
    if definicion is not None and definicion.es_local:
        local_source = source_id
        local_event_id = _texto(snapshot.get("event_id"))
        local_sid = _texto(snapshot.get("source_event_id"))
        if not local_sid:
            local_sid = _source_event_id_local(
                workspace, local_source, local_event_id
            )
        if local_sid:
            return local_source, local_sid
        return None, None

    candidato_fuente, candidato_evento = _candidato_local(fila, snapshot)
    if not candidato_fuente or not candidato_evento:
        return None, None
    local_sid = _source_event_id_local(
        workspace, candidato_fuente, candidato_evento
    )
    if not local_sid:
        return None, None
    return candidato_fuente, local_sid


def _buscar_caso(
    snapshot: dict,
    local_source_id: str | None,
    local_source_event_id: str | None,
    fingerprint: str,
) -> EventCase | None:
    if local_source_id and local_source_event_id:
        caso = db.session.execute(
            select(EventCase).where(
                EventCase.local_source_id == local_source_id,
                EventCase.local_source_event_id == local_source_event_id,
            )
        ).scalar_one_or_none()
        if caso is not None:
            return caso
    return db.session.execute(
        select(EventCase).where(
            EventCase.source_id == _texto(snapshot.get("source_id")),
            EventCase.fingerprint == fingerprint,
        )
    ).scalar_one_or_none()


def _obtener_o_crear_caso(
    snapshot: dict,
    local_source_id: str | None,
    local_source_event_id: str | None,
) -> tuple[EventCase, bool]:
    fingerprint = fingerprint_evento(snapshot)
    caso = _buscar_caso(
        snapshot, local_source_id, local_source_event_id, fingerprint
    )
    if caso is not None:
        if (
            local_source_id
            and local_source_event_id
            and not caso.local_source_event_id
        ):
            caso.local_source_id = local_source_id
            caso.local_source_event_id = local_source_event_id
        if not caso.fingerprint:
            caso.fingerprint = fingerprint
        caso.updated_at = utcnow()
        return caso, False
    caso = EventCase(
        source_id=_texto(snapshot.get("source_id")),
        local_source_id=(
            local_source_id if local_source_event_id else None
        ),
        local_source_event_id=local_source_event_id,
        fingerprint=fingerprint,
        event_time=_texto(snapshot.get("event_time")),
        latitude=_flotante(snapshot.get("latitude")),
        longitude=_flotante(snapshot.get("longitude")),
        depth_km=_flotante(snapshot.get("depth_km")),
        magnitude=_flotante(snapshot.get("magnitude")),
        original_analyst=_texto(snapshot.get("analyst")),
        snapshot=snapshot,
        status=ESTADO_CASO_ABIERTO,
    )
    db.session.add(caso)
    db.session.flush()
    return caso, True


def _inferir_resultado_informado(evento: ReviewRequestEvent) -> str | None:
    if evento.unpublished:
        return "despublicado"
    if evento.parameters_changed:
        return "actualizado"
    texto = _texto(evento.observation).lower()
    if not texto:
        return None
    if re.search(r"despublic", texto):
        return "despublicado"
    if re.search(r"actualiz|reproces|corrig|modific", texto):
        return "actualizado"
    if re.search(r"sin cambio|no cambia|no se modific|se mantiene|mantiene", texto):
        return "sin_cambios"
    return "otro"


def _sincronizar_episodio(
    episodio: EventCaseEpisode,
    solicitud: ReviewRequest,
    evento: ReviewRequestEvent,
    snapshot: dict,
) -> None:
    caso = episodio.case
    creador = solicitud.created_by
    asignado = solicitud.assigned_to
    episodio.case_id = caso.id
    episodio.request_id = solicitud.id
    episodio.request_event_id = evento.id
    episodio.job_id = solicitud.job_id
    episodio.source_id = _texto(evento.source_id)
    episodio.event_time = _texto(snapshot.get("event_time"))
    episodio.latitude = _flotante(snapshot.get("latitude"))
    episodio.longitude = _flotante(snapshot.get("longitude"))
    episodio.depth_km = _flotante(snapshot.get("depth_km"))
    episodio.magnitude = _flotante(snapshot.get("magnitude"))
    episodio.analyst = _texto(snapshot.get("analyst"))
    episodio.created_by_id = solicitud.created_by_id
    episodio.created_by_username = (
        creador.username if creador is not None else None
    )
    episodio.assigned_to_id = solicitud.assigned_to_id
    episodio.assigned_to_username = (
        asignado.username if asignado is not None else None
    )
    episodio.request_status = solicitud.status
    episodio.reported_outcome = _inferir_resultado_informado(evento)
    episodio.reported_parameters_changed = bool(evento.parameters_changed)
    episodio.reported_unpublished = bool(evento.unpublished)
    episodio.reported_updated_url = evento.updated_url
    episodio.reported_observation = evento.observation
    episodio.request_closing_note = solicitud.closing_note
    episodio.snapshot = snapshot
    episodio.opened_at = episodio.opened_at or solicitud.created_at
    episodio.notified_at = solicitud.notified_at
    episodio.closed_at = solicitud.closed_at
    if solicitud.status == "cerrada":
        if episodio.episode_status in (
            None,
            "",
            ESTADO_EPISODIO_ABIERTO,
            ESTADO_EPISODIO_PENDIENTE,
        ):
            episodio.episode_status = ESTADO_EPISODIO_PENDIENTE
        if caso.status in (
            None,
            "",
            ESTADO_CASO_ABIERTO,
            ESTADO_CASO_PENDIENTE,
        ):
            caso.status = ESTADO_CASO_PENDIENTE
    elif episodio.episode_status in (
        None,
        "",
        ESTADO_EPISODIO_ABIERTO,
        ESTADO_EPISODIO_PENDIENTE,
    ):
        episodio.episode_status = ESTADO_EPISODIO_ABIERTO
        if caso.status in (None, ""):
            caso.status = ESTADO_CASO_ABIERTO
    episodio.updated_at = utcnow()


def registrar_episodio_solicitud(
    solicitud: ReviewRequest,
    *,
    commit: bool = True,
) -> dict:
    """Crea o actualiza los episodios de seguimiento de una solicitud."""
    creados = 0
    actualizados = 0
    try:
        workspace = ruta_workspace(solicitud.job_id)
    except Exception:  # noqa: BLE001 - sin workspace se usa solo el snapshot
        workspace = None
    for evento in solicitud.events:
        snapshot = snapshot_review_event(evento)
        fila = evento.fila if isinstance(evento.fila, dict) else None
        local_source_id, local_sid = resolver_identidad_local(
            workspace, snapshot, fila
        )
        caso, nuevo_caso = _obtener_o_crear_caso(
            snapshot, local_source_id, local_sid
        )
        episodio = db.session.execute(
            select(EventCaseEpisode).where(
                EventCaseEpisode.request_id == solicitud.id,
                EventCaseEpisode.request_event_id == evento.id,
            )
        ).scalar_one_or_none()
        if episodio is None:
            episodio = EventCaseEpisode(
                case_id=caso.id,
                request_id=solicitud.id,
                request_event_id=evento.id,
                source_id=_texto(evento.source_id),
                snapshot=snapshot,
                episode_status=ESTADO_EPISODIO_ABIERTO,
            )
            db.session.add(episodio)
            creados += 1
        else:
            actualizados += 1
        episodio.case = caso
        _sincronizar_episodio(episodio, solicitud, evento, snapshot)
        db.session.flush()
        if nuevo_caso:
            LOG.debug(
                "Caso de calidad creado para %s (%s)",
                snapshot.get("event_id"),
                snapshot.get("source_id"),
            )
    if commit:
        db.session.commit()
    return {
        "creados": creados,
        "actualizados": actualizados,
    }


def actualizar_respuesta_solicitud(
    solicitud: ReviewRequest,
    *,
    commit: bool = True,
) -> dict:
    """Sincroniza estado y respuesta informada en los episodios existentes."""
    episodios = (
        db.session.execute(
            select(EventCaseEpisode).where(
                EventCaseEpisode.request_id == solicitud.id
            )
        )
        .scalars()
        .all()
    )
    eventos = {evento.id: evento for evento in solicitud.events}
    actualizados = 0
    for episodio in episodios:
        evento = eventos.get(episodio.request_event_id)
        if evento is None:
            continue
        if not isinstance(episodio.snapshot, dict):
            episodio.snapshot = snapshot_review_event(evento)
        _sincronizar_episodio(
            episodio, solicitud, evento, episodio.snapshot
        )
        actualizados += 1
    if commit:
        db.session.commit()
    return {"actualizados": actualizados}


def backfill_casos(*, job_id: str | None = None) -> dict:
    """Crea casos y episodios para las solicitudes históricas existentes."""
    consulta = select(ReviewRequest).order_by(ReviewRequest.id)
    if job_id:
        consulta = consulta.where(ReviewRequest.job_id == job_id)
    solicitudes = db.session.execute(consulta).scalars().all()
    creados = 0
    actualizados = 0
    for solicitud in solicitudes:
        resultado = registrar_episodio_solicitud(
            solicitud, commit=False
        )
        creados += resultado["creados"]
        actualizados += resultado["actualizados"]
    db.session.commit()
    return {
        "solicitudes": len(solicitudes),
        "creados": creados,
        "actualizados": actualizados,
    }


def observaciones_por_episodio(episode_id: int) -> list[EventCaseObservation]:
    return list(
        db.session.execute(
            select(EventCaseObservation)
            .where(EventCaseObservation.episode_id == episode_id)
            .order_by(EventCaseObservation.id)
        )
        .scalars()
        .all()
    )
