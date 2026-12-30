"""Seguimiento de calidad: casos persistentes y episodios de revisión."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import case, select
from sqlalchemy.orm import joinedload

from ..domain.catalogs import canonical
from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import (
    EventCase,
    EventCaseEpisode,
    EventCaseObservation,
    Job,
    JobSource,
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
        "motive": _texto(
            _primer_valor(fila.get("motivo"), evento.motive)
        ),
        "priority": _texto(
            _primer_valor(fila.get("prioridad"), evento.priority)
        ),
        "pattern": _texto(fila.get("patron")),
        "tipos_indicio": _texto(fila.get("tipos_indicio")),
        "kind": _texto(fila.get("kind")),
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
        if caso.status in (
            None,
            "",
            ESTADO_CASO_ABIERTO,
            ESTADO_CASO_PENDIENTE,
        ):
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


ESTADOS_VERIFICACION = (
    "confirmado",
    "discrepancia",
    "pendiente",
    "ambiguo",
    "no_verificable",
)


def _orden_observacion():
    return case(
        (EventCaseObservation.verification_status == "discrepancia", 0),
        (EventCaseObservation.verification_status == "pendiente", 1),
        (EventCaseObservation.verification_status == "ambiguo", 2),
        (EventCaseObservation.verification_status == "no_verificable", 3),
        (EventCaseObservation.verification_status == "confirmado", 4),
        else_=5,
    )


class SeguimientoTrabajo:
    """Episodio relacionado con un trabajo y su última verificación."""

    def __init__(
        self,
        episodio: EventCaseEpisode,
        observacion: EventCaseObservation | None,
        *,
        job_id_actual: str,
    ) -> None:
        self.episode = episodio
        self.case = episodio.case
        self.observation = observacion
        self.origen_job_id = episodio.job_id
        self.job_id = observacion.job_id if observacion else None
        self.observed_at = (
            observacion.observed_at if observacion else None
        )
        self.observed_status = (
            observacion.observed_status if observacion else ""
        )
        self.verification_status = (
            observacion.verification_status if observacion else "pendiente"
        )
        self.changes = observacion.changes if observacion else None
        self.evidence = observacion.evidence if observacion else None
        self.verificada_por_trabajo_actual = bool(
            observacion and observacion.job_id == job_id_actual
        )


class HitoTrazabilidad:
    """Paso de la historia de un evento entre distintos trabajos."""

    def __init__(
        self,
        tipo: str,
        fecha: datetime | None,
        episodio: EventCaseEpisode,
        *,
        observacion: EventCaseObservation | None = None,
        job_id_actual: str | None = None,
    ) -> None:
        self.tipo = tipo
        self.fecha = fecha
        self.episode = episodio
        self.observation = observacion
        self.job_id = (
            observacion.job_id
            if observacion is not None
            else episodio.job_id
        )
        self.request_id = episodio.request_id
        self.es_trabajo_actual = bool(
            job_id_actual and self.job_id == job_id_actual
        )


class HistoriaCaso:
    """Historia completa de un evento a través de varios trabajos."""

    def __init__(
        self,
        caso: EventCase,
        episodios: list[EventCaseEpisode],
        observaciones_por_episodio: dict[
            int, list[EventCaseObservation]
        ],
        *,
        job_id_actual: str | None = None,
        episodio_contexto: EventCaseEpisode | None = None,
        item_relacionado: SeguimientoTrabajo | None = None,
    ) -> None:
        self.case = caso
        self.episodios = list(episodios)
        self.job_id_actual = job_id_actual
        self.item = item_relacionado
        self.episode = (
            episodio_contexto
            or (item_relacionado.episode if item_relacionado else None)
            or (self.episodios[-1] if self.episodios else None)
        )
        hitos: list[HitoTrazabilidad] = []
        observaciones: list[EventCaseObservation] = []
        for episodio in self.episodios:
            hitos.append(
                HitoTrazabilidad(
                    "solicitud",
                    episodio.opened_at or episodio.created_at,
                    episodio,
                    job_id_actual=job_id_actual,
                )
            )
            if (
                episodio.closed_at is not None
                or _texto(episodio.request_status) == "cerrada"
            ):
                hitos.append(
                    HitoTrazabilidad(
                        "respuesta",
                        episodio.closed_at
                        or episodio.updated_at
                        or episodio.opened_at
                        or episodio.created_at,
                        episodio,
                        job_id_actual=job_id_actual,
                    )
                )
            for observacion in observaciones_por_episodio.get(
                episodio.id, []
            ):
                observaciones.append(observacion)
                hitos.append(
                    HitoTrazabilidad(
                        "verificacion",
                        observacion.observed_at
                        or observacion.created_at,
                        episodio,
                        observacion=observacion,
                        job_id_actual=job_id_actual,
                    )
                )
        hitos.sort(key=_clave_hito)
        self.hitos = hitos
        self.observaciones = sorted(
            observaciones, key=_clave_observacion
        )
        self.observation = (
            self.observaciones[-1] if self.observaciones else None
        )
        self.observed_at = (
            self.observation.observed_at if self.observation else None
        )
        self.observed_status = (
            self.observation.observed_status
            if self.observation
            else ""
        )
        self.verification_status = (
            self.observation.verification_status
            if self.observation
            else "pendiente"
        )
        self.changes = (
            self.observation.changes if self.observation else None
        )
        self.evidence = (
            self.observation.evidence if self.observation else None
        )
        self.origen_job_id = (
            self.episode.job_id if self.episode else None
        )
        self.job_id = (
            self.observation.job_id if self.observation else None
        )
        self.trabajos: list[str] = []
        for hito in self.hitos:
            if hito.job_id and hito.job_id not in self.trabajos:
                self.trabajos.append(hito.job_id)
        self._definir_identidad()

    def _definir_identidad(self) -> None:
        episodio = self.episode
        caso = self.case
        snapshot = (
            episodio.snapshot
            if episodio is not None
            and isinstance(episodio.snapshot, dict)
            else {}
        )
        self.local_source_id = (
            _texto(caso.local_source_id) if caso is not None else ""
        )
        self.local_source_event_id = (
            _texto(caso.local_source_event_id)
            if caso is not None
            else ""
        )
        self.event_id = _texto(snapshot.get("event_id"))
        if not self.event_id:
            self.event_id = self.local_source_event_id
        self.source_id = (
            _texto(episodio.source_id) if episodio is not None else ""
        )
        if not self.source_id and caso is not None:
            self.source_id = _texto(caso.source_id)
        self.event_time = (
            _texto(episodio.event_time) if episodio is not None else ""
        )
        if not self.event_time and caso is not None:
            self.event_time = _texto(caso.event_time)
        self.analyst = (
            _texto(episodio.analyst) if episodio is not None else ""
        )
        if not self.analyst and caso is not None:
            self.analyst = _texto(caso.original_analyst)


def _fecha_orden(valor: datetime | None) -> datetime:
    return _naive_utc(valor) or datetime.min


def _timestamp_orden(valor: datetime | None) -> float:
    if valor is None:
        return 0.0
    return _fecha_orden(valor).timestamp()


def _parse_fecha(valor) -> date | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = _texto(valor)
    if not texto:
        return None
    try:
        return datetime.strptime(texto[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _rango_fechas(
    desde, hasta
) -> tuple[date | None, date | None]:
    fecha_desde = _parse_fecha(desde)
    fecha_hasta = _parse_fecha(hasta)
    if (
        fecha_desde is not None
        and fecha_hasta is not None
        and fecha_desde > fecha_hasta
    ):
        fecha_desde, fecha_hasta = fecha_hasta, fecha_desde
    return fecha_desde, fecha_hasta


def _historia_en_rango(
    historia: HistoriaCaso,
    fecha_desde: date | None,
    fecha_hasta: date | None,
) -> bool:
    if fecha_desde is None and fecha_hasta is None:
        return True
    fecha = _parse_fecha(historia.event_time)
    if fecha is None:
        return False
    if fecha_desde is not None and fecha < fecha_desde:
        return False
    if fecha_hasta is not None and fecha > fecha_hasta:
        return False
    return True


def _historia_coincide_filtros(
    historia: HistoriaCaso,
    *,
    fecha_desde: date | None,
    fecha_hasta: date | None,
    estado: str,
    fuente: str,
    analista: str,
    revisor: str,
    termino: str,
) -> bool:
    if not _historia_en_rango(historia, fecha_desde, fecha_hasta):
        return False
    if estado and historia.verification_status != estado:
        return False
    episodios = historia.episodios
    if fuente and not any(
        _texto(episodio.source_id) == fuente
        for episodio in episodios
    ):
        return False
    if analista and not any(
        _texto(episodio.analyst) == analista
        for episodio in episodios
    ):
        return False
    if revisor and not any(
        _texto(episodio.created_by_username) == revisor
        for episodio in episodios
    ):
        return False
    if termino:
        caso = historia.case
        valores = [
            caso.local_source_id if caso else "",
            caso.local_source_event_id if caso else "",
            caso.source_id if caso else "",
        ]
        for episodio in episodios:
            snapshot = (
                episodio.snapshot
                if isinstance(episodio.snapshot, dict)
                else {}
            )
            valores.extend(
                [
                    episodio.source_id,
                    str(episodio.request_id),
                    episodio.job_id or "",
                    snapshot.get("event_id", ""),
                    snapshot.get("source_event_id", ""),
                ]
            )
        valores.extend(
            observacion.job_id or ""
            for observacion in historia.observaciones
        )
        if not any(
            termino in _texto(valor).casefold()
            for valor in valores
        ):
            return False
    return True


def _opciones_filtros_historias(
    historias: list[HistoriaCaso],
) -> dict:
    episodios = [
        episodio
        for historia in historias
        for episodio in historia.episodios
    ]
    return {
        "fuentes": sorted({
            _texto(episodio.source_id)
            for episodio in episodios
            if _texto(episodio.source_id)
        }),
        "analistas": sorted({
            _texto(episodio.analyst)
            for episodio in episodios
            if _texto(episodio.analyst)
        }),
        "revisores": sorted({
            _texto(episodio.created_by_username)
            for episodio in episodios
            if _texto(episodio.created_by_username)
        }),
    }


def _filas_tecnicas_historias(
    historias: list[HistoriaCaso],
    job_id_actual: str = "",
) -> list:
    filas = []
    for historia in historias:
        observaciones_por_episodio: dict[
            int, list[EventCaseObservation]
        ] = {}
        for observacion in historia.observaciones:
            observaciones_por_episodio.setdefault(
                observacion.episode_id, []
            ).append(observacion)
        for episodio in historia.episodios:
            observaciones = observaciones_por_episodio.get(
                episodio.id, []
            )
            if observaciones:
                filas.extend(observaciones)
            else:
                filas.append(
                    SeguimientoTrabajo(
                        episodio,
                        None,
                        job_id_actual=job_id_actual,
                    )
                )
    return filas


def _clave_hito(hito: HitoTrazabilidad) -> tuple:
    prioridad = {
        "solicitud": 0,
        "respuesta": 1,
        "verificacion": 2,
    }.get(hito.tipo, 9)
    observacion_id = (
        hito.observation.id if hito.observation is not None else 0
    )
    return (
        _fecha_orden(hito.fecha),
        prioridad,
        hito.episode.id or 0,
        observacion_id or 0,
    )


def _clave_observacion(
    observacion: EventCaseObservation,
) -> tuple:
    return (
        _fecha_orden(
            observacion.observed_at or observacion.created_at
        ),
        observacion.id or 0,
    )


def _clave_item_relacionado(item: SeguimientoTrabajo) -> tuple:
    observacion = item.observation
    if observacion is not None:
        return (
            1,
            _fecha_orden(
                observacion.observed_at or observacion.created_at
            ),
            observacion.id or 0,
            item.episode.id or 0,
        )
    return (
        0,
        _fecha_orden(
            item.episode.closed_at
            or item.episode.opened_at
            or item.episode.created_at
        ),
        0,
        item.episode.id or 0,
    )


def _cargar_historial_por_casos(
    case_ids,
) -> tuple[
    dict[int, list[EventCaseEpisode]],
    dict[int, list[EventCaseObservation]],
]:
    ids_casos = {
        int(case_id) for case_id in case_ids if case_id is not None
    }
    if not ids_casos:
        return {}, {}
    episodios = (
        db.session.execute(
            select(EventCaseEpisode)
            .where(EventCaseEpisode.case_id.in_(ids_casos))
            .order_by(EventCaseEpisode.id)
        )
        .scalars()
        .all()
    )
    por_caso: dict[int, list[EventCaseEpisode]] = {}
    ids_episodios = []
    for episodio in episodios:
        por_caso.setdefault(episodio.case_id, []).append(episodio)
        ids_episodios.append(episodio.id)
    por_episodio: dict[int, list[EventCaseObservation]] = {
        episodio_id: [] for episodio_id in ids_episodios
    }
    if ids_episodios:
        observaciones = (
            db.session.execute(
                select(EventCaseObservation)
                .where(
                    EventCaseObservation.episode_id.in_(
                        ids_episodios
                    )
                )
                .order_by(EventCaseObservation.id)
            )
            .scalars()
            .all()
        )
        for observacion in observaciones:
            por_episodio.setdefault(
                observacion.episode_id, []
            ).append(observacion)
    return por_caso, por_episodio


def _historias_relacionadas_trabajo(
    job_id: str,
) -> list[HistoriaCaso]:
    items = _items_relacionados_trabajo(job_id)
    if not items:
        return []
    grupos: dict[int, list[SeguimientoTrabajo]] = {}
    for item in items:
        case_id = item.episode.case_id
        if case_id is None and item.case is not None:
            case_id = item.case.id
        if case_id is None:
            continue
        grupos.setdefault(case_id, []).append(item)
    eps_por_caso, obs_por_episodio = _cargar_historial_por_casos(
        grupos.keys()
    )
    historias = []
    for case_id, grupo in grupos.items():
        representante = max(grupo, key=_clave_item_relacionado)
        episodios = eps_por_caso.get(case_id, [])
        caso = representante.case or (
            representante.episode.case
            if representante.episode is not None
            else None
        )
        historia = HistoriaCaso(
            caso,
            episodios,
            obs_por_episodio,
            job_id_actual=job_id,
            episodio_contexto=representante.episode,
            item_relacionado=representante,
        )
        historia.items_relacionados = grupo
        historias.append(historia)
    return historias


def _episodios_relacionados_trabajo(job_id: str) -> list[EventCaseEpisode]:
    job = db.session.get(Job, job_id)
    if job is None:
        return []
    fuentes = _fuentes_job(job_id)
    disponibles = {
        kind
        for kind, fuente in fuentes.items()
        if _texto(fuente.status) == "ok"
    }
    if not disponibles:
        return []
    job_created = _naive_utc(job.created_at)
    episodios = (
        db.session.execute(
            select(EventCaseEpisode)
            .options(joinedload(EventCaseEpisode.case))
            .where(
                EventCaseEpisode.closed_at.is_not(None),
                EventCaseEpisode.source_id.in_(disponibles),
            )
            .order_by(EventCaseEpisode.id)
        )
        .scalars()
        .all()
    )
    relacionados = []
    for episodio in episodios:
        if not _job_cubre_evento(job, episodio.event_time):
            continue
        cierre = _naive_utc(episodio.closed_at)
        if (
            job_created is not None
            and cierre is not None
            and cierre > job_created
        ):
            continue
        relacionados.append(episodio)
    return relacionados


def _items_relacionados_trabajo(job_id: str) -> list[SeguimientoTrabajo]:
    episodios = _episodios_relacionados_trabajo(job_id)
    if not episodios:
        return []
    ids = [episodio.id for episodio in episodios]
    observaciones = (
        db.session.execute(
            select(EventCaseObservation)
            .where(EventCaseObservation.episode_id.in_(ids))
            .order_by(
                EventCaseObservation.observed_at.desc(),
                EventCaseObservation.id.desc(),
            )
        )
        .scalars()
        .all()
    )
    ultimas: dict[int, EventCaseObservation] = {}
    for observacion in observaciones:
        ultimas.setdefault(observacion.episode_id, observacion)
    return [
        SeguimientoTrabajo(
            episodio,
            ultimas.get(episodio.id),
            job_id_actual=job_id,
        )
        for episodio in episodios
    ]


def resumen_observaciones_trabajo(job_id: str) -> dict:
    """Conteos de los eventos relacionados con un trabajo."""
    return _resumen_historias_trabajo(
        _historias_relacionadas_trabajo(job_id), job_id
    )


def observaciones_de_trabajo(
    job_id: str, *, limit: int | None = None
) -> list[EventCaseObservation]:
    """Observaciones de seguimiento generadas al verificar un trabajo."""
    consulta = (
        select(EventCaseObservation)
        .where(EventCaseObservation.job_id == job_id)
        .order_by(
            _orden_observacion(),
            EventCaseObservation.observed_at.desc(),
            EventCaseObservation.id.desc(),
        )
    )
    if limit is not None:
        consulta = consulta.limit(max(1, int(limit)))
    return list(db.session.execute(consulta).scalars().all())


def listar_observaciones_trabajo(
    job_id: str,
    *,
    page: int = 1,
    per_page: int = 50,
    desde: str = "",
    hasta: str = "",
    estado: str = "",
    fuente: str = "",
    analista: str = "",
    revisor: str = "",
    q: str = "",
) -> dict:
    """Listado paginado de eventos con su historia completa entre trabajos."""
    page = max(1, int(page or 1))
    per_page = max(1, min(int(per_page or 50), 100))
    estado = _texto(estado).lower()
    if estado not in ESTADOS_VERIFICACION:
        estado = ""
    fecha_desde, fecha_hasta = _rango_fechas(desde, hasta)
    fuente = _texto(fuente)
    analista = _texto(analista)
    revisor = _texto(revisor)
    termino = _texto(q).casefold()
    historias = _historias_relacionadas_trabajo(job_id)
    resumen = _resumen_historias_trabajo(historias, job_id)
    filtrados = [
        historia
        for historia in historias
        if _historia_coincide_filtros(
            historia,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            estado=estado,
            fuente=fuente,
            analista=analista,
            revisor=revisor,
            termino=termino,
        )
    ]
    filtrados.sort(
        key=lambda historia: (
            _timestamp_orden(historia.observed_at),
            historia.observation.id
            if historia.observation
            else 0,
        ),
        reverse=True,
    )
    filtrados.sort(
        key=lambda historia: _orden_verificacion(
            historia.verification_status
        )
    )
    total = len(filtrados)
    pages = (total + per_page - 1) // per_page if total else 0
    if pages and page > pages:
        page = pages
    inicio = (page - 1) * per_page
    pagina = filtrados[inicio:inicio + per_page]
    return {
        "items": pagina,
        "filas_tecnicas": _filas_tecnicas_historias(pagina, job_id),
        "total": total,
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "resumen": resumen,
        "filtros": {
            "desde": fecha_desde.isoformat() if fecha_desde else "",
            "hasta": fecha_hasta.isoformat() if fecha_hasta else "",
            "estado": estado,
            "fuente": fuente,
            "analista": analista,
            "revisor": revisor,
            "q": _texto(q),
        },
    }


def _resumen_historias_trabajo(
    historias: list[HistoriaCaso], job_id: str
) -> dict:
    conteos = {clave: 0 for clave in ESTADOS_VERIFICACION}
    for historia in historias:
        estado = _texto(historia.verification_status)
        if estado in conteos:
            conteos[estado] += 1
    de_este = 0
    en_otro = 0
    sin_observacion = 0
    for historia in historias:
        item = historia.item
        observacion = item.observation if item is not None else None
        if observacion is None:
            sin_observacion += 1
        elif observacion.job_id == job_id:
            de_este += 1
        else:
            en_otro += 1
    return {
        "total": len(historias),
        **conteos,
        "otros": 0,
        "de_este_trabajo": de_este,
        "en_otro_trabajo": en_otro,
        "sin_observacion": sin_observacion,
    }


def _orden_verificacion(estado: str) -> int:
    orden = {
        "discrepancia": 0,
        "pendiente": 1,
        "ambiguo": 2,
        "no_verificable": 3,
        "confirmado": 4,
    }
    return orden.get(_texto(estado), 5)


def opciones_filtros_trabajo(job_id: str) -> dict:
    """Opciones de filtros para los eventos relacionados con un trabajo."""
    return _opciones_filtros_historias(
        _historias_relacionadas_trabajo(job_id)
    )


def _clave_episodio_contexto(episodio: EventCaseEpisode) -> tuple:
    return (
        _fecha_orden(episodio.opened_at or episodio.created_at),
        episodio.id or 0,
    )


def _cargar_historias_de_casos(
    casos: list[EventCase],
    *,
    job_id_actual: str | None = None,
) -> list[HistoriaCaso]:
    eps_por_caso, obs_por_episodio = _cargar_historial_por_casos(
        [caso.id for caso in casos]
    )
    historias = []
    for caso in casos:
        episodios = eps_por_caso.get(caso.id, [])
        if not episodios:
            continue
        contexto = max(episodios, key=_clave_episodio_contexto)
        historias.append(
            HistoriaCaso(
                caso,
                episodios,
                obs_por_episodio,
                job_id_actual=job_id_actual,
                episodio_contexto=contexto,
            )
        )
    return historias


def _resumen_historias_globales(
    historias: list[HistoriaCaso],
) -> dict:
    conteos = {clave: 0 for clave in ESTADOS_VERIFICACION}
    for historia in historias:
        estado = _texto(historia.verification_status)
        if estado in conteos:
            conteos[estado] += 1
    return {"total": len(historias), **conteos, "otros": 0}


def _clave_evento_historia(historia: HistoriaCaso) -> tuple:
    return (
        _parse_fecha(historia.event_time) or date.min,
        historia.case.id if historia.case is not None else 0,
    )


def listar_historias_eventos(
    *,
    page: int = 1,
    per_page: int = 20,
    desde: str = "",
    hasta: str = "",
    estado: str = "",
    fuente: str = "",
    analista: str = "",
    revisor: str = "",
    q: str = "",
) -> dict:
    """Historias de eventos filtradas por fecha del evento, sin trabajo fijo."""
    page = max(1, int(page or 1))
    per_page = max(1, min(int(per_page or 20), 100))
    estado = _texto(estado).lower()
    if estado not in ESTADOS_VERIFICACION:
        estado = ""
    fecha_desde, fecha_hasta = _rango_fechas(desde, hasta)
    fuente = _texto(fuente)
    analista = _texto(analista)
    revisor = _texto(revisor)
    termino = _texto(q).casefold()

    consulta = select(EventCase).where(
        EventCase.id.in_(select(EventCaseEpisode.case_id))
    )
    if fecha_desde is not None:
        consulta = consulta.where(
            EventCase.event_time >= fecha_desde.isoformat()
        )
    if fecha_hasta is not None:
        limite = fecha_hasta + timedelta(days=1)
        consulta = consulta.where(
            EventCase.event_time < limite.isoformat()
        )
    casos = list(
        db.session.execute(consulta).scalars().all()
    )
    historias = _cargar_historias_de_casos(casos)
    opciones = _opciones_filtros_historias(historias)
    resumen = _resumen_historias_globales(historias)
    filtrados = [
        historia
        for historia in historias
        if _historia_coincide_filtros(
            historia,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            estado=estado,
            fuente=fuente,
            analista=analista,
            revisor=revisor,
            termino=termino,
        )
    ]
    filtrados.sort(
        key=_clave_evento_historia,
        reverse=True,
    )
    total = len(filtrados)
    pages = (total + per_page - 1) // per_page if total else 0
    if pages and page > pages:
        page = pages
    inicio = (page - 1) * per_page
    pagina = filtrados[inicio:inicio + per_page]
    return {
        "items": pagina,
        "filas_tecnicas": _filas_tecnicas_historias(pagina),
        "total": total,
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "resumen": resumen,
        "opciones": opciones,
        "filtros": {
            "desde": fecha_desde.isoformat() if fecha_desde else "",
            "hasta": fecha_hasta.isoformat() if fecha_hasta else "",
            "estado": estado,
            "fuente": fuente,
            "analista": analista,
            "revisor": revisor,
            "q": _texto(q),
        },
    }


def seguimiento_solicitud(
    request_id: int, *, job_id_actual: str | None = None
) -> dict[int, HistoriaCaso]:
    """Historia completa de cada evento de una solicitud."""
    episodios = (
        db.session.execute(
            select(EventCaseEpisode)
            .where(EventCaseEpisode.request_id == request_id)
            .order_by(EventCaseEpisode.id)
        )
        .scalars()
        .all()
    )
    if not episodios:
        return {}
    ids_casos = {episodio.case_id for episodio in episodios}
    casos = {
        caso.id: caso
        for caso in db.session.execute(
            select(EventCase).where(EventCase.id.in_(ids_casos))
        )
        .scalars()
        .all()
    }
    eps_por_caso, obs_por_episodio = _cargar_historial_por_casos(
        ids_casos
    )
    salida: dict[int, HistoriaCaso] = {}
    for episodio in episodios:
        historia = HistoriaCaso(
            casos.get(episodio.case_id),
            eps_por_caso.get(episodio.case_id, []),
            obs_por_episodio,
            job_id_actual=job_id_actual,
            episodio_contexto=episodio,
        )
        salida[episodio.request_event_id] = historia
    return salida


def _naive_utc(valor: datetime | None) -> datetime | None:
    if valor is None:
        return None
    if valor.tzinfo is not None:
        return valor.astimezone(UTC).replace(tzinfo=None)
    return valor


def _fecha_hora_texto(texto) -> datetime | None:
    limpio = " ".join(str(texto or "").strip().split())
    if not limpio:
        return None
    for formato in (
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
    ):
        try:
            return datetime.strptime(limpio, formato)
        except ValueError:
            continue
    return None


def _job_cubre_evento(job: Job, event_time) -> bool:
    inicio = _naive_utc(job.period_start)
    fin = _naive_utc(job.period_end)
    evento = _fecha_hora_texto(event_time)
    if inicio is None or fin is None or evento is None:
        return False
    return inicio <= evento <= fin


def _fuentes_job(job_id: str) -> dict[str, JobSource]:
    filas = (
        db.session.execute(
            select(JobSource).where(JobSource.job_id == job_id)
        )
        .scalars()
        .all()
    )
    return {fila.kind: fila for fila in filas}


def _fuente_ok(fuentes: dict[str, JobSource], source_id: str) -> bool:
    fuente = fuentes.get(_texto(source_id))
    return fuente is not None and _texto(fuente.status) == "ok"


def _snapshot_canonico(evento: dict, source_id: str) -> dict:
    latitud = _flotante(evento.get("latitude"))
    longitud = _flotante(evento.get("longitude"))
    profundidad = _flotante(evento.get("depth_km"))
    magnitud = _flotante(evento.get("magnitude"))
    return {
        "source_id": _texto(source_id or evento.get("source_id")),
        "event_id": _texto(evento.get("event_id")),
        "source_event_id": _texto(evento.get("source_event_id")),
        "event_time": _texto(evento.get("event_time")),
        "latitude": round(latitud, 3) if latitud is not None else None,
        "longitude": round(longitud, 3) if longitud is not None else None,
        "depth_km": (
            round(profundidad, 3) if profundidad is not None else None
        ),
        "magnitude": round(magnitud, 3) if magnitud is not None else None,
        "magnitude_type": _texto(evento.get("magnitude_type")),
        "analyst": _texto(evento.get("analyst")),
        "fila_catalogo": evento.get("raw_index"),
        "origin_id": _texto(evento.get("origin_id")),
        "cruce": None,
    }


def _evento_local(
    workspace: Path | None,
    local_source: str | None,
    local_sid: str | None,
) -> dict | None:
    if not workspace or not local_source or not local_sid:
        return None
    try:
        eventos = canonical.leer_canonico_eventos(
            workspace, local_source, [local_sid]
        )
    except Exception:  # noqa: BLE001 - workspace ilegible o ausente
        return None
    return eventos[0] if eventos else None


def _cruce_publicacion(
    workspace: Path,
    local_source: str,
    local_sid: str,
    local_event: dict,
) -> tuple[bool | None, str]:
    """True si el evento local sigue cruzando con Eventquery en el trabajo."""
    try:
        from . import indicios

        for fila in indicios.leer_calidad(workspace, local_source):
            if _texto(fila.get("id_evento_fuente")) != local_sid and (
                _texto(fila.get("evento"))
                != _texto(local_event.get("event_id"))
            ):
                continue
            estado = _texto(fila.get("cruce_eventquery"))
            if estado == "con_cruce":
                return True, "calidad"
            if estado == "sin_cruce":
                return False, "calidad"
            break
        estado = indicios.estado_cruce_eventquery(
            workspace, local_source, local_event
        )
        if estado is True:
            return True, "atribucion"
        if estado is False:
            return False, "atribucion"
    except Exception:  # noqa: BLE001 - el cruce es informativo
        LOG.exception(
            "No se pudo resolver el cruce de publicación para %s",
            local_sid,
        )
    return None, ""


def _distancia_km(
    lat_a: float | None,
    lon_a: float | None,
    lat_b: float | None,
    lon_b: float | None,
) -> float:
    if None in (lat_a, lon_a, lat_b, lon_b):
        return float("inf")
    radio = 6371.0
    phi1 = math.radians(float(lat_a))
    phi2 = math.radians(float(lat_b))
    dphi = math.radians(float(lat_b) - float(lat_a))
    dlambda = math.radians(float(lon_b) - float(lon_a))
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * radio * math.asin(min(1.0, math.sqrt(a)))


def _diferencias_evento(antes: dict, despues: dict) -> dict:
    cambios: dict[str, dict] = {}
    tiempo_antes = _fecha_hora_texto(antes.get("event_time"))
    tiempo_despues = _fecha_hora_texto(despues.get("event_time"))
    if tiempo_antes is not None and tiempo_despues is not None:
        delta = abs((tiempo_despues - tiempo_antes).total_seconds())
        if delta > 2.0:
            cambios["event_time"] = {
                "antes": _texto(antes.get("event_time")),
                "despues": _texto(despues.get("event_time")),
                "diferencia_s": round(delta, 1),
            }
    elif _texto(antes.get("event_time")) != _texto(
        despues.get("event_time")
    ) and antes.get("event_time") and despues.get("event_time"):
        cambios["event_time"] = {
            "antes": _texto(antes.get("event_time")),
            "despues": _texto(despues.get("event_time")),
        }

    lat_a = _flotante(antes.get("latitude"))
    lon_a = _flotante(antes.get("longitude"))
    lat_b = _flotante(despues.get("latitude"))
    lon_b = _flotante(despues.get("longitude"))
    distancia = _distancia_km(lat_a, lon_a, lat_b, lon_b)
    if math.isfinite(distancia) and distancia > 5.0:
        cambios["latitude"] = {
            "antes": lat_a,
            "despues": lat_b,
        }
        cambios["longitude"] = {
            "antes": lon_a,
            "despues": lon_b,
        }
        cambios["distancia_km"] = round(distancia, 1)

    for campo, tolerancia in (("depth_km", 1.0), ("magnitude", 0.15)):
        valor_antes = _flotante(antes.get(campo))
        valor_despues = _flotante(despues.get(campo))
        if valor_antes is None or valor_despues is None:
            continue
        if abs(valor_despues - valor_antes) > tolerancia:
            cambios[campo] = {
                "antes": valor_antes,
                "despues": valor_despues,
            }

    tipo_antes = _texto(antes.get("magnitude_type")).lower()
    tipo_despues = _texto(despues.get("magnitude_type")).lower()
    if tipo_antes and tipo_despues and tipo_antes != tipo_despues:
        cambios["magnitude_type"] = {
            "antes": _texto(antes.get("magnitude_type")),
            "despues": _texto(despues.get("magnitude_type")),
        }

    analista_antes = _texto(antes.get("analyst"))
    analista_despues = _texto(despues.get("analyst"))
    if (
        analista_antes
        and analista_despues
        and analista_antes.casefold() != analista_despues.casefold()
    ):
        cambios["analyst"] = {
            "antes": analista_antes,
            "despues": analista_despues,
        }
    return cambios


def _buscar_publicado(
    workspace: Path,
    source_id: str,
    before_snapshot: dict,
    *,
    max_dt_s: float = 300.0,
    max_dist_km: float = 300.0,
) -> list[tuple[float, float, float, dict]]:
    if not source_id:
        return []
    tiempo_antes = _fecha_hora_texto(before_snapshot.get("event_time"))
    if tiempo_antes is None:
        return []
    lat_antes = _flotante(before_snapshot.get("latitude"))
    lon_antes = _flotante(before_snapshot.get("longitude"))
    try:
        eventos = canonical.leer_canonico(workspace, source_id)
    except Exception:  # noqa: BLE001 - el catálogo puede faltar
        return []
    candidatos = []
    for evento in eventos:
        tiempo = _fecha_hora_texto(evento.get("event_time"))
        if tiempo is None:
            continue
        dt = abs((tiempo - tiempo_antes).total_seconds())
        if dt > max_dt_s:
            continue
        distancia = _distancia_km(
            lat_antes,
            lon_antes,
            _flotante(evento.get("latitude")),
            _flotante(evento.get("longitude")),
        )
        if distancia > max_dist_km:
            continue
        score = dt / 60.0 + distancia / 10.0
        candidatos.append((score, dt, distancia, evento))
    candidatos.sort(key=lambda item: item[0])
    return candidatos


def _estado_verificacion(
    resultado_informado: str | None, observado: str
) -> str:
    if observado == "ambiguo":
        return "ambiguo"
    if observado == "no_verificable":
        return "no_verificable"
    if observado not in ("actualizado", "despublicado", "sin_cambios"):
        return "pendiente"
    if resultado_informado == observado:
        return "confirmado"
    if resultado_informado in (
        "actualizado",
        "despublicado",
        "sin_cambios",
    ):
        return "discrepancia"
    return "pendiente"


def _verificar_episodio(
    job: Job,
    workspace: Path,
    episodio: EventCaseEpisode,
    antes: dict,
    es_referencia: bool,
) -> dict:
    caso = episodio.case
    local_source = _texto(caso.local_source_id)
    local_sid = _texto(caso.local_source_event_id)
    evidencia: dict = {
        "job_id": job.id,
        "job_created_at": (
            job.created_at.isoformat() if job.created_at else ""
        ),
        "job_period_start": (
            job.period_start.isoformat() if job.period_start else ""
        ),
        "job_period_end": (
            job.period_end.isoformat() if job.period_end else ""
        ),
        "local_source_id": local_source,
        "local_source_event_id": local_sid,
    }

    if es_referencia:
        if local_source and local_sid:
            evento_local = _evento_local(
                workspace, local_source, local_sid
            )
            if evento_local is None:
                evidencia["motivo"] = (
                    "No se encontró la contraparte local en el trabajo."
                )
                return {
                    "observed_status": "no_verificable",
                    "verification_status": "no_verificable",
                    "matched_method": "local_source_event_id",
                    "observed_snapshot": None,
                    "changes": {},
                    "evidence": evidencia,
                }
            observado = _snapshot_canonico(
                evento_local, local_source
            )
            cruce, metodo_cruce = _cruce_publicacion(
                workspace, local_source, local_sid, evento_local
            )
            evidencia["publication_cruce"] = cruce
            evidencia["publication_match_method"] = metodo_cruce
            evidencia["local_event_id"] = observado.get("event_id")
            evidencia["local_origin_id"] = observado.get("origin_id")
            if cruce is False:
                cambios = _diferencias_evento(antes, observado)
                return {
                    "observed_status": "despublicado",
                    "verification_status": _estado_verificacion(
                        episodio.reported_outcome, "despublicado"
                    ),
                    "matched_method": "local_source_event_id",
                    "observed_snapshot": observado,
                    "changes": cambios,
                    "evidence": evidencia,
                }
            if cruce is True:
                cambios = _diferencias_evento(antes, observado)
                observado_estado = (
                    "actualizado" if cambios else "sin_cambios"
                )
                return {
                    "observed_status": observado_estado,
                    "verification_status": _estado_verificacion(
                        episodio.reported_outcome, observado_estado
                    ),
                    "matched_method": "local_source_event_id",
                    "observed_snapshot": observado,
                    "changes": cambios,
                    "evidence": evidencia,
                }

            candidatos = _buscar_publicado(
                workspace, episodio.source_id, antes
            )
            if len(candidatos) == 1:
                _score, dt, distancia, evento = candidatos[0]
                observado = _snapshot_canonico(
                    evento, episodio.source_id
                )
                cambios = _diferencias_evento(antes, observado)
                observado_estado = (
                    "actualizado" if cambios else "sin_cambios"
                )
                evidencia["fallback_dt_s"] = round(dt, 1)
                evidencia["fallback_dist_km"] = round(distancia, 1)
                return {
                    "observed_status": observado_estado,
                    "verification_status": _estado_verificacion(
                        episodio.reported_outcome, observado_estado
                    ),
                    "matched_method": "publicado_aproximado",
                    "observed_snapshot": observado,
                    "changes": cambios,
                    "evidence": evidencia,
                }
            evidencia["motivo"] = (
                "No se pudo determinar si el evento publicado permanece "
                "en Eventquery."
            )
            return {
                "observed_status": "ambiguo",
                "verification_status": "ambiguo",
                "matched_method": "local_source_event_id",
                "observed_snapshot": None,
                "changes": {},
                "evidence": evidencia,
            }

        candidatos = _buscar_publicado(
            workspace, episodio.source_id, antes
        )
        if not candidatos:
            return {
                "observed_status": "despublicado",
                "verification_status": _estado_verificacion(
                    episodio.reported_outcome, "despublicado"
                ),
                "matched_method": "publicado_aproximado",
                "observed_snapshot": None,
                "changes": {},
                "evidence": evidencia,
            }
        if len(candidatos) > 1:
            mejor = candidatos[0]
            segundo = candidatos[1]
            if mejor[0] >= segundo[0] * 0.4:
                evidencia["candidatos"] = len(candidatos)
                evidencia["motivo"] = (
                    "Hay más de un evento publicado compatible."
                )
                return {
                    "observed_status": "ambiguo",
                    "verification_status": "ambiguo",
                    "matched_method": "publicado_aproximado",
                    "observed_snapshot": None,
                    "changes": {},
                    "evidence": evidencia,
                }
        _score, dt, distancia, evento = candidatos[0]
        observado = _snapshot_canonico(evento, episodio.source_id)
        cambios = _diferencias_evento(antes, observado)
        observado_estado = "actualizado" if cambios else "sin_cambios"
        evidencia["fallback_dt_s"] = round(dt, 1)
        evidencia["fallback_dist_km"] = round(distancia, 1)
        return {
            "observed_status": observado_estado,
            "verification_status": _estado_verificacion(
                episodio.reported_outcome, observado_estado
            ),
            "matched_method": "publicado_aproximado",
            "observed_snapshot": observado,
            "changes": cambios,
            "evidence": evidencia,
        }

    if not local_source or not local_sid:
        evidencia["motivo"] = (
            "El episodio local no tiene identidad estable registrada."
        )
        return {
            "observed_status": "no_verificable",
            "verification_status": "no_verificable",
            "matched_method": "",
            "observed_snapshot": None,
            "changes": {},
            "evidence": evidencia,
        }
    evento_local = _evento_local(workspace, local_source, local_sid)
    if evento_local is None:
        evidencia["motivo"] = (
            "No se encontró el evento local en el trabajo nuevo."
        )
        return {
            "observed_status": "no_verificable",
            "verification_status": "no_verificable",
            "matched_method": "local_source_event_id",
            "observed_snapshot": None,
            "changes": {},
            "evidence": evidencia,
        }
    observado = _snapshot_canonico(evento_local, local_source)
    cambios = _diferencias_evento(antes, observado)
    observado_estado = "actualizado" if cambios else "sin_cambios"
    evidencia["local_event_id"] = observado.get("event_id")
    evidencia["local_origin_id"] = observado.get("origin_id")
    return {
        "observed_status": observado_estado,
        "verification_status": _estado_verificacion(
            episodio.reported_outcome, observado_estado
        ),
        "matched_method": "local_source_event_id",
        "observed_snapshot": observado,
        "changes": cambios,
        "evidence": evidencia,
    }


def verificar_casos_trabajo(
    job_id: str, *, commit: bool = True
) -> dict:
    """Verifica episodios pendientes contra un trabajo recién terminado."""
    job = db.session.get(Job, job_id)
    if job is None or job.status != "done":
        return {
            "episodios": 0,
            "observaciones": 0,
            "creadas": 0,
            "actualizadas": 0,
            "confirmados": 0,
            "discrepancias": 0,
            "pendientes": 0,
        }
    try:
        workspace = ruta_workspace(job.id)
    except Exception:  # noqa: BLE001 - sin contexto de app
        return {
            "episodios": 0,
            "observaciones": 0,
            "creadas": 0,
            "actualizadas": 0,
            "confirmados": 0,
            "discrepancias": 0,
            "pendientes": 0,
        }
    if not workspace.is_dir():
        return {
            "episodios": 0,
            "observaciones": 0,
            "creadas": 0,
            "actualizadas": 0,
            "confirmados": 0,
            "discrepancias": 0,
            "pendientes": 0,
        }

    episodios = (
        db.session.execute(
            select(EventCaseEpisode)
            .where(
                EventCaseEpisode.episode_status
                == ESTADO_EPISODIO_PENDIENTE
            )
            .order_by(EventCaseEpisode.id)
        )
        .scalars()
        .all()
    )
    fuentes = _fuentes_job(job.id)
    job_created = _naive_utc(job.created_at)
    ahora = utcnow()
    creadas = 0
    actualizadas = 0
    confirmados = 0
    discrepancias = 0
    pendientes = 0
    observaciones = 0

    for episodio in episodios:
        if episodio.job_id == job.id:
            continue
        base_cierre = _naive_utc(
            episodio.closed_at or episodio.opened_at
        )
        if (
            job_created is not None
            and base_cierre is not None
            and job_created <= base_cierre
        ):
            continue
        if not _job_cubre_evento(job, episodio.event_time):
            continue
        fuente = _texto(episodio.source_id)
        if not _fuente_ok(fuentes, fuente):
            continue
        caso = episodio.case
        if caso is None:
            continue
        local_source = _texto(caso.local_source_id)
        if local_source and not _fuente_ok(fuentes, local_source):
            continue
        antes = (
            episodio.snapshot
            if isinstance(episodio.snapshot, dict)
            else {}
        )
        definicion = (
            fuentes_manifest.por_id(fuente) if fuente else None
        )
        es_referencia = bool(
            definicion is not None and definicion.es_referencia
        )
        resultado = _verificar_episodio(
            job, workspace, episodio, antes, es_referencia
        )
        observacion = db.session.execute(
            select(EventCaseObservation).where(
                EventCaseObservation.episode_id == episodio.id,
                EventCaseObservation.job_id == job.id,
            )
        ).scalar_one_or_none()
        if observacion is None:
            observacion = EventCaseObservation(
                case_id=caso.id,
                episode_id=episodio.id,
                job_id=job.id,
                observed_at=ahora,
                created_at=ahora,
            )
            db.session.add(observacion)
            creadas += 1
        else:
            actualizadas += 1
        observacion.case_id = caso.id
        observacion.verification_job_created_at = job.created_at
        observacion.matched_method = resultado["matched_method"]
        observacion.observed_status = resultado["observed_status"]
        observacion.verification_status = resultado[
            "verification_status"
        ]
        observacion.before_snapshot = antes
        observacion.observed_snapshot = resultado[
            "observed_snapshot"
        ]
        observacion.changes = resultado["changes"]
        observacion.evidence = resultado["evidence"]
        observacion.observed_at = ahora
        observaciones += 1

        estado = resultado["verification_status"]
        if estado == "confirmado":
            episodio.episode_status = ESTADO_EPISODIO_CONFIRMADO
            caso.status = ESTADO_CASO_CONFIRMADO
            confirmados += 1
        elif estado == "discrepancia":
            episodio.episode_status = ESTADO_EPISODIO_DISCREPANCIA
            caso.status = ESTADO_CASO_DISCREPANCIA
            discrepancias += 1
        else:
            pendientes += 1
        episodio.updated_at = ahora
        caso.updated_at = ahora
        db.session.flush()

    if commit:
        db.session.commit()
    return {
        "episodios": len(episodios),
        "observaciones": observaciones,
        "creadas": creadas,
        "actualizadas": actualizadas,
        "confirmados": confirmados,
        "discrepancias": discrepancias,
        "pendientes": pendientes,
    }
