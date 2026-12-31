"""Consultas y creación de solicitudes de revisión."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from flask import current_app, has_request_context, request
from sqlalchemy import and_, or_
from sqlalchemy.orm import joinedload, selectinload

from ..domain.catalogs import canonical
from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import (
    Job,
    ReviewRequest,
    ReviewRequestEvent,
    ReviewRequestNotification,
    User,
)
from ..security import tiene_permiso, tiene_rol
from . import indicios, referencias, review_drafts
from .analysts import usuarios_analistas_activos
from .workspace import ruta_workspace

ESTADOS_ACTIVOS = ("borrador", "notificada", "en_proceso")

ESTADOS_SOLICITUD = ("borrador", "notificada", "en_proceso", "cerrada")

BADGES_ESTADO = {
    "borrador": "text-bg-info text-dark",
    "notificada": "text-bg-warning text-dark",
    "en_proceso": "text-bg-primary",
    "cerrada": "text-bg-success",
}
ESTADOS_ALERTA_PERFIL = ("notificada", "en_proceso")

ETIQUETAS_ESTADO = {
    "en_bandeja": "En bandeja",
    "enviando": "Enviando",
    "borrador": "Borrador",
    "notificada": "Notificada",
    "en_proceso": "En proceso",
    "cerrada": "Cerrada",
}

_PRIORIDAD_ESTADO = {
    "en_proceso": 6,
    "notificada": 5,
    "borrador": 4,
    "enviando": 3,
    "en_bandeja": 3,
    "cerrada": 1,
}


def usuarios_analistas() -> list[User]:
    return usuarios_analistas_activos()


def usuarios_respondedores() -> list[User]:
    """Usuarios activos capacitados para responder una revisión."""
    usuarios = db.session.execute(
        db.select(User).order_by(User.username)
    ).scalars()
    return [
        usuario
        for usuario in usuarios
        if usuario.active
        and tiene_permiso(usuario, "revisiones.responder")
        and (
            tiene_rol(usuario, "analista")
            or tiene_rol(usuario, "supervisor")
        )
    ]


def supervisores_con_correo() -> list[User]:
    """Usuarios activos con rol supervisor y correo, para copias del aviso."""
    usuarios = db.session.execute(
        db.select(User).order_by(User.email, User.username)
    ).scalars()
    return [
        usuario
        for usuario in usuarios
        if usuario.active
        and str(usuario.email or "").strip()
        and tiene_rol(usuario, "supervisor")
    ]


def copias_unicas(correos, excluir: str = "") -> list[str]:
    """Normaliza y deduplica correos; omite el destinatario principal."""
    vistos = {
        str(excluir or "").strip().casefold()
    } - {""}
    salida: list[str] = []
    for correo in correos or []:
        limpio = str(correo or "").strip()
        clave = limpio.casefold()
        if not limpio or clave in vistos:
            continue
        vistos.add(clave)
        salida.append(limpio)
    return salida


def _trabajos_para_actualizaciones() -> list[Job]:
    return list(
        db.session.execute(
            db.select(Job)
            .options(selectinload(Job.sources))
            .where(Job.status == "done")
            .order_by(Job.created_at.desc(), Job.id.desc())
        )
        .scalars()
        .all()
    )


def _fuentes_disponibles_trabajo(trabajo: Job) -> set[str]:
    return {
        _texto(fuente.kind)
        for fuente in (trabajo.sources or [])
        if _texto(fuente.status) == "ok"
    }


def _trabajo_cubre_fecha_evento(
    trabajo: Job, event_time
) -> bool:
    fecha = _fecha_hora_utc(event_time)
    inicio = _fecha_hora_utc(trabajo.period_start)
    fin = _fecha_hora_utc(trabajo.period_end)
    if fecha is None or inicio is None or fin is None:
        return True
    return inicio.date() <= fecha.date() <= fin.date()


def _es_trabajo_posterior(origen, trabajo: Job) -> bool:
    if origen is None:
        return True
    if trabajo.id == origen.id:
        return False
    origen_creado = _fecha_hora_utc(origen.created_at)
    creado = _fecha_hora_utc(trabajo.created_at)
    if origen_creado is not None and creado is not None:
        return creado > origen_creado
    return True


def actualizaciones_solicitud(
    solicitud: ReviewRequest,
    *,
    trabajos_posteriores: list[Job] | None = None,
) -> dict:
    """Cambios detectados en trabajos posteriores para una solicitud."""
    eventos = list(solicitud.events or [])
    base = {
        "datos_cambiados": False,
        "eventos": len(eventos),
        "eventos_cambiados": 0,
        "trabajos_actualizados": [],
        "trabajo_actualizado_id": None,
        "cambios": [],
        "resumen_cambios": "",
        "detalle_eventos": [],
    }
    if not eventos:
        return base
    if trabajos_posteriores is None:
        trabajos_posteriores = _trabajos_para_actualizaciones()
    origen = solicitud.job
    candidatos = [
        trabajo
        for trabajo in trabajos_posteriores
        if _es_trabajo_posterior(origen, trabajo)
    ]
    if not candidatos:
        return base
    fuentes_por_trabajo = {
        trabajo.id: _fuentes_disponibles_trabajo(trabajo)
        for trabajo in candidatos
    }
    detalle_eventos: list[dict] = []
    trabajos: list[str] = []
    cambios_todos: list[dict] = []
    for evento in eventos:
        datos = _datos_evento_solicitud(evento, solicitud)
        fuente = _texto(datos.get("fuente"))
        if not fuente:
            continue
        for trabajo in candidatos:
            if fuente not in fuentes_por_trabajo.get(trabajo.id, set()):
                continue
            if not _trabajo_cubre_fecha_evento(
                trabajo, datos.get("event_time")
            ):
                continue
            indice = _indice_eventos_trabajo(trabajo.id)
            resueltos = _resolver_evento_otro_trabajo(datos, indice)
            if not resueltos:
                continue
            cambios = []
            for _clave, meta in resueltos:
                cambios = _cambios_evento(datos, meta)
                break
            if cambios:
                event_id = _texto(datos.get("event_id"))
                detalle_eventos.append(
                    {
                        "evento": event_id,
                        "evento_id": event_id,
                        "fuente": fuente,
                        "job_id": trabajo.id,
                        "trabajo_creado": trabajo.created_at,
                        "cambios": cambios,
                    }
                )
                if trabajo.id not in trabajos:
                    trabajos.append(trabajo.id)
                for cambio in cambios:
                    cambios_todos.append(
                        {
                            **cambio,
                            "evento": event_id,
                            "job_id": trabajo.id,
                        }
                    )
            break
    if not detalle_eventos:
        return base
    resumen = " · ".join(
        f"{cambio['evento']}: {cambio['campo']}: "
        f"{cambio['anterior']} → {cambio['actual']}"
        for cambio in cambios_todos
    )
    return {
        **base,
        "datos_cambiados": True,
        "eventos_cambiados": len(detalle_eventos),
        "trabajos_actualizados": trabajos,
        "trabajo_actualizado_id": trabajos[0] if trabajos else None,
        "cambios": cambios_todos,
        "resumen_cambios": resumen,
        "detalle_eventos": detalle_eventos,
    }


def alertas_perfil(usuario) -> list[dict]:
    """Solicitudes activas notificadas al analista o enviadas por el usuario."""
    if usuario is None or getattr(usuario, "id", None) is None:
        return []
    if not tiene_permiso(usuario, "revisiones.ver"):
        return []
    cache = None
    if has_request_context():
        cache = request.environ.get("_rcs_alertas_perfil_cache")
        if cache is None:
            cache = {}
            request.environ["_rcs_alertas_perfil_cache"] = cache
        if usuario.id in cache:
            return cache[usuario.id]
    enviada = ReviewRequest.notifications.any(
        ReviewRequestNotification.status == "enviado"
    )
    asignada = and_(
        ReviewRequest.assigned_to_id == usuario.id,
        or_(ReviewRequest.email_sent_at.is_not(None), enviada),
    )
    remitente = ReviewRequest.notifications.any(
        and_(
            ReviewRequestNotification.sender_id == usuario.id,
            ReviewRequestNotification.status.in_(("enviado", "omitido")),
        )
    )
    solicitudes = (
        db.session.execute(
            db.select(ReviewRequest)
            .options(
                selectinload(ReviewRequest.events),
                joinedload(ReviewRequest.job),
            )
            .where(ReviewRequest.status.in_(ESTADOS_ALERTA_PERFIL))
            .where(or_(asignada, remitente))
            .order_by(
                ReviewRequest.notified_at.desc(),
                ReviewRequest.id.desc(),
            )
        )
        .scalars()
        .all()
    )
    trabajos_posteriores = (
        _trabajos_para_actualizaciones() if solicitudes else []
    )
    alertas = []
    for solicitud in solicitudes:
        alerta = {
            "id": solicitud.id,
            "estado": solicitud.status,
            "etiqueta_estado": ETIQUETAS_ESTADO.get(
                solicitud.status, solicitud.status
            ),
            "badge_estado": BADGES_ESTADO.get(
                solicitud.status, "text-bg-light text-dark"
            ),
            "eventos": len(solicitud.events),
        }
        alerta.update(
            actualizaciones_solicitud(
                solicitud,
                trabajos_posteriores=trabajos_posteriores,
            )
        )
        alertas.append(alerta)
    if cache is not None:
        cache[usuario.id] = alertas
    return alertas


def _resumen(solicitud: ReviewRequest) -> dict:
    return {
        "id": solicitud.id,
        "estado": solicitud.status,
        "activa": solicitud.status in ESTADOS_ACTIVOS,
        "asignada": (
            solicitud.assigned_to.username
            if solicitud.assigned_to is not None
            else ""
        ),
        "asignada_id": solicitud.assigned_to_id,
        "creada_por_id": solicitud.created_by_id,
        "notificada": solicitud.notified_at,
        "cerrada": solicitud.closed_at,
    }


def mapa_solicitudes(job_id: str, source_id: str) -> dict[str, dict]:
    """Última solicitud por evento, priorizando las activas."""
    solicitudes = (
        db.session.execute(
            db.select(ReviewRequest)
            .options(
                selectinload(ReviewRequest.events),
                joinedload(ReviewRequest.assigned_to),
            )
            .where(
                ReviewRequest.job_id == job_id,
                ReviewRequest.source_id == source_id,
            )
            .order_by(
                ReviewRequest.notified_at.desc(), ReviewRequest.id.desc()
            )
        )
        .scalars()
        .all()
    )
    mapa: dict[str, dict] = {}
    for solicitud in solicitudes:
        resumen = _resumen(solicitud)
        for evento in solicitud.events:
            if evento.source_id != source_id:
                continue
            actual = mapa.get(evento.event_id)
            if actual is None:
                mapa[evento.event_id] = resumen
            elif not actual["activa"] and resumen["activa"]:
                mapa[evento.event_id] = resumen
    return mapa


def solicitud_de_evento(
    job_id: str, source_id: str, event_id: str
) -> dict | None:
    return mapa_solicitudes(job_id, source_id).get(event_id)


def _prioridad_info(info: dict) -> int:
    prioridad = _PRIORIDAD_ESTADO.get(str(info.get("estado") or ""), 0)
    return prioridad * 10 + (1 if info.get("propia") else 0)


def _info_solicitud(solicitud: ReviewRequest) -> dict:
    return {
        "estado": solicitud.status,
        "etiqueta": ETIQUETAS_ESTADO.get(
            solicitud.status, solicitud.status
        ),
        "id": solicitud.id,
        "solicitud_id": solicitud.id,
        "solicitud_job_id": solicitud.job_id,
        "otro_trabajo": False,
        "creada_por": (
            solicitud.created_by.username
            if solicitud.created_by is not None
            else ""
        ),
        "creada_por_id": solicitud.created_by_id,
        "asignada": (
            solicitud.assigned_to.username
            if solicitud.assigned_to is not None
            else ""
        ),
        "asignada_id": solicitud.assigned_to_id,
        "activa": solicitud.status in ESTADOS_ACTIVOS,
        "notificada": (
            solicitud.notified_at
            if solicitud.status != "borrador"
            else None
        ),
        "cerrada": solicitud.closed_at,
        "creada_en": solicitud.created_at,
        "origen": "solicitud",
        "propia": False,
        "bandeja_usuario": "",
        "bandeja_usuario_id": None,
    }


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _claves_evento_solicitud(
    evento: ReviewRequestEvent,
    solicitud: ReviewRequest,
) -> tuple[tuple[str, str], ...]:
    """Claves de un evento de solicitud, priorizando el snapshot guardado.

    Las solicitudes antiguas o creadas desde una bandeja mixta pueden tener
    ``ReviewRequestEvent.source_id`` con la fuente de la solicitud completa.
    El snapshot ``fila.fuente``/``fila.evento`` conserva la clave real.
    """
    fila = evento.fila if isinstance(evento.fila, dict) else {}
    fuente_db = _texto(evento.source_id) or _texto(solicitud.source_id)
    evento_db = _texto(evento.event_id)
    fuente_fila = _texto(fila.get("fuente"))
    evento_fila = _texto(fila.get("evento"))
    if fuente_fila and evento_fila:
        principal = (fuente_fila, evento_fila)
    else:
        principal = (fuente_db, evento_db)
    claves: list[tuple[str, str]] = []
    if principal[0] and principal[1]:
        claves.append(principal)
    respaldo = (fuente_db, evento_db)
    if respaldo[0] and respaldo[1] and respaldo not in claves:
        claves.append(respaldo)
    return tuple(claves)


_TOLERANCIA_TIEMPO_SEGUNDOS = 60.0
_TOLERANCIA_TIEMPO_MISMO_ID_SEGUNDOS = 6 * 3600.0
_TOLERANCIA_DISTANCIA_KM = 20.0
_TOLERANCIA_DISTANCIA_MISMO_ID_KM = 100.0


def _flotante(valor) -> float | None:
    if valor is None or valor == "":
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _primer_valor(diccionario: dict, claves) -> object:
    for clave in claves:
        valor = diccionario.get(clave)
        if valor not in (None, ""):
            return valor
    return None


def _fecha_hora_utc(valor) -> datetime | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        fecha = valor
    else:
        texto = str(valor).strip().replace("T", " ")
        if not texto:
            return None
        try:
            fecha = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        except ValueError:
            return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=UTC)
    return fecha.astimezone(UTC)


def _distancia_km(lat1, lon1, lat2, lon2) -> float | None:
    a_lat = _flotante(lat1)
    a_lon = _flotante(lon1)
    b_lat = _flotante(lat2)
    b_lon = _flotante(lon2)
    if None in (a_lat, a_lon, b_lat, b_lon):
        return None
    rad = math.radians
    dlat = rad(b_lat - a_lat)
    dlon = rad(b_lon - a_lon)
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(rad(a_lat))
        * math.cos(rad(b_lat))
        * math.sin(dlon / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def _datos_evento_solicitud(
    evento: ReviewRequestEvent,
    solicitud: ReviewRequest,
) -> dict:
    """Datos de identidad de un evento de solicitud para cruzarlo con otro trabajo."""
    fila = evento.fila if isinstance(evento.fila, dict) else {}
    claves = _claves_evento_solicitud(evento, solicitud)
    fuente, event_id = claves[0] if claves else ("", "")
    latitud = evento.latitude
    if latitud is None:
        latitud = _flotante(
            _primer_valor(fila, ("latitud", "lat", "latitude"))
        )
    longitud = evento.longitude
    if longitud is None:
        longitud = _flotante(
            _primer_valor(fila, ("longitud", "lon", "longitude"))
        )
    profundidad = evento.depth_km
    if profundidad is None:
        profundidad = _flotante(
            _primer_valor(fila, ("profundidad_km", "prof", "depth_km"))
        )
    magnitud = evento.magnitude
    if magnitud is None:
        magnitud = _flotante(
            _primer_valor(fila, ("magnitud", "mag", "magnitude"))
        )
    return {
        "fuente": fuente,
        "event_id": event_id,
        "source_event_id": (
            _texto(evento.source_event_id)
            or _texto(fila.get("id_evento_fuente"))
            or _texto(fila.get("source_event_id"))
        ),
        "event_time": (
            _texto(evento.event_time)
            or _texto(fila.get("fecha_hora"))
            or _texto(fila.get("fecha"))
            or _texto(fila.get("event_time"))
        ),
        "latitude": latitud,
        "longitude": longitud,
        "depth_km": profundidad,
        "magnitude": magnitud,
        "magnitude_type": (
            _texto(evento.magnitude_type)
            or _texto(fila.get("magnitud_tipo"))
            or _texto(fila.get("tipo_mag"))
            or _texto(fila.get("magnitude_type"))
        ),
    }


def _indice_eventos_trabajo(job_id: str) -> dict[str, list[dict]]:
    """Eventos canónicos del trabajo actual indexados por fuente."""
    cache = None
    if has_request_context():
        cache = request.environ.get("_rcs_review_eventos_cache")
        if cache is None:
            cache = {}
            request.environ["_rcs_review_eventos_cache"] = cache
        if job_id in cache:
            return cache[job_id]
    try:
        fuentes = fuentes_manifest.cargar()
    except Exception:  # noqa: BLE001 - el manifiesto es opcional en pruebas
        fuentes = ()
    workspace = ruta_workspace(job_id)
    indice: dict[str, list[dict]] = {}
    for fuente in fuentes:
        try:
            registros = canonical.leer_canonico(workspace, fuente.id)
        except Exception:  # noqa: BLE001 - la fuente es opcional
            registros = []
        lista: list[dict] = []
        for registro in registros:
            event_id = _texto(registro.get("event_id"))
            if not event_id:
                continue
            lista.append(
                {
                    "source_id": fuente.id,
                    "event_id": event_id,
                    "source_event_id": _texto(
                        registro.get("source_event_id")
                    ),
                    "event_time": registro.get("event_time") or "",
                    "latitude": registro.get("latitude"),
                    "longitude": registro.get("longitude"),
                    "depth_km": registro.get("depth_km"),
                    "magnitude": registro.get("magnitude"),
                    "magnitude_type": registro.get("magnitude_type") or "",
                    "fila_catalogo": registro.get("raw_index"),
                }
            )
        indice[fuente.id] = lista
    if cache is not None:
        cache[job_id] = indice
    return indice


def _puntaje_candidato(datos: dict, candidato: dict) -> tuple[float, float]:
    t_snap = _fecha_hora_utc(datos.get("event_time"))
    t_cand = _fecha_hora_utc(candidato.get("event_time"))
    if t_snap is not None and t_cand is not None:
        dt = abs((t_cand - t_snap).total_seconds())
    else:
        dt = float("inf")
    distancia = _distancia_km(
        datos.get("latitude"),
        datos.get("longitude"),
        candidato.get("latitude"),
        candidato.get("longitude"),
    )
    return dt, distancia if distancia is not None else float("inf")


def _resolver_evento_otro_trabajo(
    datos: dict,
    indice: dict[str, list[dict]],
) -> list[tuple[tuple[str, str], dict]]:
    """Busca el evento equivalente del trabajo actual para una solicitud ajena.

    Primero usa ``source_event_id``; luego el ``event_id`` con hora compatible
    y, si el identificador secuencial cambió entre extracciones, la cercanía
    temporal y geográfica. Así se evitan colisiones de IDs entre trabajos de
    períodos distintos.
    """
    fuente = datos.get("fuente") or ""
    event_id = datos.get("event_id") or ""
    candidatos = indice.get(fuente) or []
    if not candidatos:
        return []
    source_event_id = datos.get("source_event_id") or ""
    if source_event_id:
        exactos = [
            candidato
            for candidato in candidatos
            if candidato.get("source_event_id") == source_event_id
        ]
        if exactos:
            exactos.sort(
                key=lambda candidato: _puntaje_candidato(datos, candidato)
            )
            candidato = exactos[0]
            return [((fuente, candidato["event_id"]), candidato)]
    t_snap = _fecha_hora_utc(datos.get("event_time"))
    if t_snap is not None:
        mismo_id: list[tuple[float, float, dict]] = []
        for candidato in candidatos:
            if candidato.get("event_id") != event_id:
                continue
            t_cand = _fecha_hora_utc(candidato.get("event_time"))
            if t_cand is None:
                continue
            dt = abs((t_cand - t_snap).total_seconds())
            distancia = _distancia_km(
                datos.get("latitude"),
                datos.get("longitude"),
                candidato.get("latitude"),
                candidato.get("longitude"),
            )
            if dt <= _TOLERANCIA_TIEMPO_SEGUNDOS:
                mismo_id.append(
                    (dt, distancia if distancia is not None else 0.0, candidato)
                )
            elif (
                dt <= _TOLERANCIA_TIEMPO_MISMO_ID_SEGUNDOS
                and (
                    distancia is None
                    or distancia <= _TOLERANCIA_DISTANCIA_MISMO_ID_KM
                )
            ):
                mismo_id.append(
                    (dt, distancia if distancia is not None else 0.0, candidato)
                )
        if mismo_id:
            mismo_id.sort(key=lambda item: (item[0], item[1]))
            candidato = mismo_id[0][2]
            return [((fuente, candidato["event_id"]), candidato)]
        cercanos: list[tuple[float, float, dict]] = []
        for candidato in candidatos:
            t_cand = _fecha_hora_utc(candidato.get("event_time"))
            if t_cand is None:
                continue
            dt = abs((t_cand - t_snap).total_seconds())
            if dt > _TOLERANCIA_TIEMPO_SEGUNDOS:
                continue
            distancia = _distancia_km(
                datos.get("latitude"),
                datos.get("longitude"),
                candidato.get("latitude"),
                candidato.get("longitude"),
            )
            if (
                distancia is None
                or distancia > _TOLERANCIA_DISTANCIA_KM
            ):
                continue
            cercanos.append((dt, distancia, candidato))
        if cercanos:
            cercanos.sort(key=lambda item: (item[0], item[1]))
            candidato = cercanos[0][2]
            return [((fuente, candidato["event_id"]), candidato)]
        return []
    if event_id:
        for candidato in candidatos:
            if candidato.get("event_id") == event_id:
                return [((fuente, event_id), candidato)]
    return []


def _cambios_evento(snapshot: dict, actual: dict) -> list[dict]:
    """Diferencias relevantes entre el snapshot de la solicitud y el evento actual."""
    cambios: list[dict] = []
    t_snap = _fecha_hora_utc(snapshot.get("event_time"))
    t_act = _fecha_hora_utc(actual.get("event_time"))
    if t_snap is not None and t_act is not None:
        if abs((t_act - t_snap).total_seconds()) > 0.5:
            cambios.append(
                {
                    "campo": "Hora",
                    "anterior": snapshot.get("event_time") or "",
                    "actual": actual.get("event_time") or "",
                }
            )
    lat_snap = _flotante(snapshot.get("latitude"))
    lon_snap = _flotante(snapshot.get("longitude"))
    lat_act = _flotante(actual.get("latitude"))
    lon_act = _flotante(actual.get("longitude"))
    distancia = _distancia_km(lat_snap, lon_snap, lat_act, lon_act)
    if distancia is not None and distancia > 0.1:
        cambios.append(
            {
                "campo": "Ubicación",
                "anterior": f"{lat_snap:.3f}, {lon_snap:.3f}",
                "actual": f"{lat_act:.3f}, {lon_act:.3f}",
            }
        )
    prof_snap = _flotante(snapshot.get("depth_km"))
    prof_act = _flotante(actual.get("depth_km"))
    if prof_snap is not None and prof_act is not None:
        if abs(prof_act - prof_snap) > 0.1:
            cambios.append(
                {
                    "campo": "Profundidad",
                    "anterior": f"{prof_snap:g} km",
                    "actual": f"{prof_act:g} km",
                }
            )
    mag_snap = _flotante(snapshot.get("magnitude"))
    mag_act = _flotante(actual.get("magnitude"))
    if mag_snap is not None and mag_act is not None:
        if abs(mag_act - mag_snap) > 0.05:
            cambios.append(
                {
                    "campo": "Magnitud",
                    "anterior": f"{mag_snap:g}",
                    "actual": f"{mag_act:g}",
                }
            )
    tipo_snap = _texto(snapshot.get("magnitude_type"))
    tipo_act = _texto(actual.get("magnitude_type"))
    if tipo_snap and tipo_act and tipo_snap != tipo_act:
        cambios.append(
            {
                "campo": "Tipo de magnitud",
                "anterior": tipo_snap,
                "actual": tipo_act,
            }
        )
    return cambios


def _mapa_equivalencias(
    job_id: str,
    snapshots=(),
) -> tuple[
    dict[tuple[str, str], set[tuple[str, str]]],
    dict[tuple[str, str], dict],
]:
    """Eventos equivalentes entre la referencia y las fuentes locales.

    Reutiliza la atribución de Eventquery y, además, los candidatos guardados
    en los snapshots de solicitudes y bandejas. Las claves son siempre
    ``(fuente, evento)`` y el mapa es simétrico.
    """
    workspace = ruta_workspace(job_id)
    padre: dict[tuple[str, str], tuple[str, str]] = {}

    def buscar(clave: tuple[str, str]) -> tuple[str, str]:
        padre.setdefault(clave, clave)
        raiz = clave
        while padre[raiz] != raiz:
            raiz = padre[raiz]
        actual = clave
        while padre[actual] != actual:
            siguiente = padre[actual]
            padre[actual] = raiz
            actual = siguiente
        return raiz

    def unir(a: tuple[str, str], b: tuple[str, str]) -> None:
        if not a[0] or not a[1] or not b[0] or not b[1] or a == b:
            return
        raiz_a = buscar(a)
        raiz_b = buscar(b)
        if raiz_a != raiz_b:
            padre[raiz_b] = raiz_a

    canonicos: dict[str, list[dict]] = {}
    try:
        referencia = fuentes_manifest.referencia()
        canonicos[referencia.id] = canonical.leer_canonico(
            workspace, referencia.id
        )
        soluciones = referencias.soluciones_por_referencia(
            workspace, canonicos
        )
        por_fila_referencia = {
            str(evento.get("raw_index")): _texto(evento.get("event_id"))
            for evento in canonicos[referencia.id]
            if evento.get("raw_index") not in (None, "")
            and _texto(evento.get("event_id"))
        }
        for fila, lista in soluciones.items():
            evento_ref = por_fila_referencia.get(str(fila))
            if not evento_ref:
                continue
            clave_ref = (referencia.id, evento_ref)
            for item in lista:
                fuente = _texto(item.get("fuente"))
                evento_local = _texto(item.get("evento_local"))
                if fuente and evento_local:
                    unir(clave_ref, (fuente, evento_local))
    except Exception:  # noqa: BLE001 - la relación es opcional
        pass

    try:
        referencia = fuentes_manifest.referencia()
        if indicios.ruta_cruce_eventquery(workspace).is_file():
            datos = indicios.leer_detalle_cruce(workspace)
            for item in (datos.get("sin_cruce") or {}).get("eventos") or []:
                evento_ref = _texto(item.get("evento"))
                if not evento_ref:
                    continue
                for campo in ("candidato", "candidato_ampliado"):
                    candidato = item.get(campo) or {}
                    fuente = _texto(candidato.get("fuente"))
                    evento_local = _texto(candidato.get("evento_local"))
                    if fuente and evento_local:
                        unir(
                            (referencia.id, evento_ref),
                            (fuente, evento_local),
                        )
    except Exception:  # noqa: BLE001 - el cruce es opcional
        pass

    for clave, fila in snapshots or ():
        if (
            not clave
            or not clave[0]
            or not clave[1]
            or not isinstance(fila, dict)
        ):
            continue
        cruce = fila.get("cruce")
        if not isinstance(cruce, dict):
            continue
        candidato = cruce.get("candidato")
        if not isinstance(candidato, dict):
            continue
        otra_fuente = _texto(candidato.get("fuente"))
        otro_evento = _texto(candidato.get("evento_local"))
        if otra_fuente and otro_evento:
            unir(clave, (otra_fuente, otro_evento))

    for fuente_id in sorted({clave[0] for clave in padre}):
        if not fuente_id or fuente_id in canonicos:
            continue
        if fuentes_manifest.por_id(fuente_id) is None:
            continue
        try:
            canonicos[fuente_id] = canonical.leer_canonico(
                workspace, fuente_id
            )
        except Exception:  # noqa: BLE001
            canonicos[fuente_id] = []

    metadatos: dict[tuple[str, str], dict] = {}
    for fuente_id, eventos in canonicos.items():
        for evento in eventos:
            event_id = _texto(evento.get("event_id"))
            if not event_id:
                continue
            metadatos[(fuente_id, event_id)] = {
                "event_time": evento.get("event_time") or "",
                "latitude": evento.get("latitude"),
                "longitude": evento.get("longitude"),
                "fila_catalogo": evento.get("raw_index"),
                "source_event_id": evento.get("source_event_id") or "",
            }

    agrupados: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for clave in list(padre):
        agrupados.setdefault(buscar(clave), set()).add(clave)
    equivalencias: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for grupo in agrupados.values():
        if len(grupo) < 2:
            continue
        for clave in grupo:
            equivalencias[clave] = grupo
    return equivalencias, metadatos


def _propagar_equivalencias(
    mapa: dict[tuple[str, str], dict],
    equivalencias: dict[tuple[str, str], set[tuple[str, str]]],
    metadatos: dict[tuple[str, str], dict],
) -> None:
    """Comparte el estado entre un evento y sus contrapartes."""
    for origen, info in list(mapa.items()):
        grupo = equivalencias.get(origen)
        if not grupo:
            continue
        for destino in grupo:
            if destino == origen:
                continue
            meta = metadatos.get(destino) or {}
            copia = {
                **info,
                "fuente": destino[0],
                "fila_catalogo": meta.get("fila_catalogo"),
                "event_time": meta.get("event_time", ""),
                "latitude": meta.get("latitude"),
                "longitude": meta.get("longitude"),
                "source_event_id": meta.get("source_event_id", ""),
                "equivalente": True,
                "fuente_original": origen[0],
                "evento_original": origen[1],
            }
            actual = mapa.get(destino)
            if actual is None or _prioridad_info(copia) > _prioridad_info(
                actual
            ):
                mapa[destino] = copia


def estados_eventos(
    job_id: str,
    source_ids: list[str] | None = None,
    user_id: int | None = None,
    excluir_bandeja_user_id: int | None = None,
    incluir_otros_trabajos: bool = False,
) -> dict[tuple[str, str], dict]:
    """Estado de revisión por ``(fuente, evento)`` para todo el trabajo.

    Combina las solicitudes de revisión con las bandejas Redis de todos los
    usuarios y propaga cada estado a las contrapartes relacionadas entre la
    fuente de referencia y las fuentes locales. Las solicitudes activas tienen
    prioridad sobre las bandejas y estas sobre las solicitudes cerradas.

    Con ``incluir_otros_trabajos=True`` también considera solicitudes de otros
    trabajos cuyos eventos son equivalentes a los del trabajo actual, para que
    la columna Solicitud conserve la trazabilidad entre trabajos solapados.
    """
    permitidas = set(source_ids or [])
    mapa: dict[tuple[str, str], dict] = {}
    snapshots: list[tuple[tuple[str, str], dict | None]] = []
    indice_otros = (
        _indice_eventos_trabajo(job_id)
        if incluir_otros_trabajos
        else {}
    )

    consulta = db.select(ReviewRequest).options(
        selectinload(ReviewRequest.events),
        joinedload(ReviewRequest.created_by),
        joinedload(ReviewRequest.assigned_to),
    )
    if not incluir_otros_trabajos:
        consulta = consulta.where(ReviewRequest.job_id == job_id)
    solicitudes = (
        db.session.execute(
            consulta.order_by(
                ReviewRequest.notified_at.desc(),
                ReviewRequest.id.desc(),
            )
        )
        .scalars()
        .all()
    )
    for solicitud in solicitudes:
        info = _info_solicitud(solicitud)
        otro_trabajo = solicitud.job_id != job_id
        info["otro_trabajo"] = otro_trabajo
        for evento in solicitud.events:
            if otro_trabajo:
                datos = _datos_evento_solicitud(evento, solicitud)
                resueltos = _resolver_evento_otro_trabajo(
                    datos, indice_otros
                )
                for clave, meta in resueltos:
                    cambios = _cambios_evento(datos, meta)
                    info_evento = {
                        **info,
                        "fuente": clave[0],
                        "fila_catalogo": meta.get("fila_catalogo"),
                        "event_time": meta.get("event_time", ""),
                        "latitude": meta.get("latitude"),
                        "longitude": meta.get("longitude"),
                        "source_event_id": meta.get("source_event_id", ""),
                        "datos_cambiados": bool(cambios),
                        "cambios": cambios,
                    }
                    actual = mapa.get(clave)
                    if actual is None or _prioridad_info(
                        info_evento
                    ) > _prioridad_info(actual):
                        mapa[clave] = info_evento
                continue
            claves_evento = _claves_evento_solicitud(evento, solicitud)
            for clave_evento in claves_evento:
                snapshots.append((clave_evento, evento.fila))
            for clave in claves_evento:
                actual = mapa.get(clave)
                info_evento = {
                    **info,
                    "fuente": clave[0],
                    "fila_catalogo": evento.fila_catalogo,
                    "event_time": evento.event_time,
                    "latitude": evento.latitude,
                    "longitude": evento.longitude,
                    "source_event_id": evento.source_event_id,
                    "datos_cambiados": False,
                    "cambios": [],
                }
                if actual is None or _prioridad_info(
                    info_evento
                ) > _prioridad_info(actual):
                    mapa[clave] = info_evento

    try:
        bandejas = review_drafts.listar_bandejas(job_id)
    except review_drafts.BandejaError:
        bandejas = {}
    if bandejas:
        usuario_ids = set(bandejas)
        for items in bandejas.values():
            for item in items:
                if item.get("assigned_to_id"):
                    usuario_ids.add(int(item["assigned_to_id"]))
        usuarios = {
            usuario.id: usuario
            for usuario in db.session.execute(
                db.select(User).where(User.id.in_(usuario_ids))
            ).scalars()
        }
        for propietario_id, items in bandejas.items():
            propietario = usuarios.get(propietario_id)
            nombre = (
                propietario.username if propietario is not None else ""
            )
            for item in items:
                fila = item.get("fila") or {}
                fuente = str(fila.get("fuente") or "").strip()
                evento = str(fila.get("evento") or "").strip()
                if fuente and evento:
                    snapshots.append(((fuente, evento), fila))
                if propietario_id == excluir_bandeja_user_id:
                    continue
                if not fuente or not evento:
                    continue
                asignado_id = item.get("assigned_to_id")
                asignado = (
                    usuarios.get(int(asignado_id))
                    if asignado_id is not None
                    else None
                )
                info = {
                    "estado": (
                        "enviando"
                        if item.get("estado") == "enviando"
                        else "en_bandeja"
                    ),
                    "etiqueta": (
                        "Enviando"
                        if item.get("estado") == "enviando"
                        else "En bandeja"
                    ),
                    "solicitud_id": None,
                    "solicitud_job_id": job_id,
                    "otro_trabajo": False,
                    "creada_por": nombre,
                    "creada_por_id": propietario_id,
                    "asignada": (
                        asignado.username if asignado is not None else ""
                    ),
                    "asignada_id": (
                        int(asignado_id)
                        if asignado_id is not None
                        else None
                    ),
                    "activa": True,
                    "notificada": None,
                    "cerrada": None,
                    "creada_en": item.get("agregado_en"),
                    "origen": "bandeja",
                    "propia": propietario_id == user_id,
                    "bandeja_usuario": nombre,
                    "bandeja_usuario_id": propietario_id,
                    "fuente": fuente,
                    "fila_catalogo": fila.get("fila_catalogo"),
                    "event_time": fila.get("fecha_hora", ""),
                    "latitude": fila.get("latitud"),
                    "longitude": fila.get("longitud"),
                    "source_event_id": fila.get("id_evento_fuente", ""),
                    "datos_cambiados": False,
                    "cambios": [],
                }
                clave = (fuente, evento)
                actual = mapa.get(clave)
                if actual is None or _prioridad_info(info) > _prioridad_info(
                    actual
                ):
                    mapa[clave] = info
    if mapa:
        equivalencias, metadatos = _mapa_equivalencias(job_id, snapshots)
        _propagar_equivalencias(mapa, equivalencias, metadatos)
    if permitidas:
        mapa = {
            clave: info
            for clave, info in mapa.items()
            if clave[0] in permitidas
        }
    return mapa


def solicitudes_eventos(
    job_id: str,
    source_ids: list[str] | None = None,
    incluir_otros_trabajos: bool = False,
) -> tuple[
    dict[tuple[str, str], list[dict]],
    dict[tuple[str, int], list[dict]],
]:
    """Solicitudes formales asociadas a cada evento del trabajo.

    A diferencia de :func:`estados_eventos`, conserva todas las solicitudes
    distintas que tocan un evento (incluidas las cerradas), para resumir
    cuántas hay por estado en cada grupo. Devuelve también el índice por
    ``(fuente, fila_catalogo)`` como respaldo para eventos antiguos.

    Con ``incluir_otros_trabajos=True`` suma las solicitudes de otros trabajos
    cuyos eventos son equivalentes a los del trabajo actual.
    """
    permitidas = set(source_ids or [])
    consulta = (
        db.select(ReviewRequestEvent, ReviewRequest)
        .join(
            ReviewRequest,
            ReviewRequestEvent.request_id == ReviewRequest.id,
        )
        .order_by(ReviewRequest.id, ReviewRequestEvent.id)
    )
    if not incluir_otros_trabajos:
        consulta = consulta.where(ReviewRequest.job_id == job_id)
    filas = db.session.execute(consulta).all()
    if not filas:
        return {}, {}

    snapshots = []
    jobs_solicitud: dict[int, str] = {}
    for evento, solicitud in filas:
        jobs_solicitud[solicitud.id] = solicitud.job_id
        if solicitud.job_id != job_id:
            continue
        for clave_evento in _claves_evento_solicitud(evento, solicitud):
            snapshots.append((clave_evento, evento.fila))

    equivalencias, metadatos = _mapa_equivalencias(job_id, snapshots)
    indice_otros = (
        _indice_eventos_trabajo(job_id)
        if incluir_otros_trabajos
        else {}
    )
    por_evento: dict[tuple[str, str], dict[int, str]] = {}
    por_fila: dict[tuple[str, int], dict[int, str]] = {}

    def _registrar(
        clave: tuple[str, str],
        solicitud: ReviewRequest,
        fila_catalogo,
    ) -> None:
        if permitidas and clave[0] not in permitidas:
            return
        por_evento.setdefault(clave, {})[solicitud.id] = solicitud.status
        if fila_catalogo is not None:
            por_fila.setdefault(
                (clave[0], fila_catalogo), {}
            )[solicitud.id] = solicitud.status

    for evento, solicitud in filas:
        if solicitud.job_id == job_id:
            directas = _claves_evento_solicitud(evento, solicitud)
            claves = set(directas)
            for clave_evento in directas:
                claves.update(equivalencias.get(clave_evento) or ())
            for clave_evento in claves:
                fila_catalogo = (
                    evento.fila_catalogo
                    if clave_evento in directas
                    else (metadatos.get(clave_evento) or {}).get(
                        "fila_catalogo"
                    )
                )
                _registrar(clave_evento, solicitud, fila_catalogo)
            continue
        datos = _datos_evento_solicitud(evento, solicitud)
        resueltos = _resolver_evento_otro_trabajo(datos, indice_otros)
        for clave_directa, meta in resueltos:
            claves = {clave_directa}
            claves.update(equivalencias.get(clave_directa) or ())
            for clave_evento in claves:
                if clave_evento == clave_directa:
                    fila_catalogo = meta.get("fila_catalogo")
                else:
                    fila_catalogo = (
                        metadatos.get(clave_evento) or {}
                    ).get("fila_catalogo")
                _registrar(clave_evento, solicitud, fila_catalogo)

    def _listas(
        mapa: dict[tuple, dict[int, str]],
    ) -> dict[tuple, list[dict]]:
        return {
            clave: [
                {
                    "id": solicitud_id,
                    "estado": estado,
                    "etiqueta": ETIQUETAS_ESTADO.get(estado, estado),
                    "job_id": jobs_solicitud.get(solicitud_id, ""),
                    "otro_trabajo": (
                        jobs_solicitud.get(solicitud_id) != job_id
                    ),
                }
                for solicitud_id, estado in sorted(ids.items())
            ]
            for clave, ids in mapa.items()
        }

    return _listas(por_evento), _listas(por_fila)


def contar_solicitudes_por_estado(
    eventos: list[dict],
) -> dict[str, int]:
    """Cuenta solicitudes distintas por estado en una lista de eventos."""
    conteo = {estado: 0 for estado in ESTADOS_SOLICITUD}
    vistos: set[str] = set()
    for evento in eventos:
        for solicitud in evento.get("revision_solicitudes") or ():
            if not isinstance(solicitud, dict):
                continue
            solicitud_id = solicitud.get("id")
            estado = str(solicitud.get("estado") or "")
            if solicitud_id is None or estado not in conteo:
                continue
            clave = str(solicitud_id)
            if clave in vistos:
                continue
            vistos.add(clave)
            conteo[estado] += 1
    return conteo


def texto_conflicto(conflicto: dict) -> str:
    """Mensaje legible para un evento que ya está en revisión."""
    if conflicto.get("origen") == "bandeja":
        if conflicto.get("propia"):
            return "El evento ya está en tu bandeja."
        usuario = conflicto.get("bandeja_usuario") or "otro revisor"
        return f"El evento ya está en la bandeja de {usuario}."
    solicitud_id = conflicto.get("solicitud_id")
    etiqueta = conflicto.get("etiqueta") or conflicto.get("estado") or ""
    if solicitud_id:
        origen = ""
        if conflicto.get("otro_trabajo") and conflicto.get("solicitud_job_id"):
            origen = f" del trabajo {str(conflicto['solicitud_job_id'])[:8]}"
        return (
            f"El evento ya está en la solicitud #{solicitud_id} "
            f"({etiqueta}){origen}."
        )
    return "El evento ya está en revisión."


def conflictos(
    job_id: str,
    source_id: str,
    event_ids: list[str],
    *,
    incluir_bandeja: bool = False,
    incluir_otros_trabajos: bool = True,
    user_id: int | None = None,
    excluir_bandeja_user_id: int | None = None,
) -> list[dict]:
    """Solicitudes activas o bandejas que ya contienen alguno de los eventos.

    También considera contrapartes equivalentes entre la fuente de referencia
    y las fuentes locales para no volver a solicitar el mismo evento sísmico
    desde otra fuente. Con ``incluir_otros_trabajos=True`` revisa además
    solicitudes activas de otros trabajos; si los datos del evento cambiaron
    respecto del snapshot solicitado, no bloquea una nueva revisión.
    """
    if not event_ids:
        return []
    consulta = (
        db.select(ReviewRequestEvent, ReviewRequest)
        .join(
            ReviewRequest,
            ReviewRequestEvent.request_id == ReviewRequest.id,
        )
        .where(ReviewRequest.status.in_(ESTADOS_ACTIVOS))
    )
    if not incluir_otros_trabajos:
        consulta = consulta.where(ReviewRequest.job_id == job_id)
    filas = db.session.execute(
        consulta.order_by(
            ReviewRequest.notified_at.desc(),
            ReviewRequest.id.desc(),
        )
    ).all()
    snapshots = []
    for evento, solicitud in filas:
        if solicitud.job_id != job_id:
            continue
        for clave_evento in _claves_evento_solicitud(evento, solicitud):
            snapshots.append((clave_evento, evento.fila))
    try:
        bandejas = review_drafts.listar_bandejas(job_id)
    except review_drafts.BandejaError:
        bandejas = {}
    for items in bandejas.values():
        for item in items:
            fila = item.get("fila") or {}
            fuente = _texto(fila.get("fuente"))
            evento = _texto(fila.get("evento"))
            if fuente and evento:
                snapshots.append(((fuente, evento), fila))
    equivalencias, _ = _mapa_equivalencias(job_id, snapshots)
    indice_otros = (
        _indice_eventos_trabajo(job_id)
        if incluir_otros_trabajos
        else {}
    )
    claves_solicitadas: dict[tuple[str, str], set[str]] = {}
    for event_id in event_ids:
        clave = (source_id, event_id)
        for equivalente in equivalencias.get(clave) or {clave}:
            claves_solicitadas.setdefault(equivalente, set()).add(
                event_id
            )
    conflictos: list[dict] = []
    vistos: set[str] = set()
    for evento, solicitud in filas:
        otro_trabajo = solicitud.job_id != job_id
        directas = _claves_evento_solicitud(evento, solicitud)
        claves_evento: list[tuple[tuple[str, str], bool]] = []
        if otro_trabajo:
            datos = _datos_evento_solicitud(evento, solicitud)
            for clave, meta in _resolver_evento_otro_trabajo(
                datos, indice_otros
            ):
                claves_evento.append(
                    (clave, bool(_cambios_evento(datos, meta)))
                )
        else:
            claves_evento = [(clave, False) for clave in directas]
        solicitados: set[str] = set()
        for clave_evento, cambiado in claves_evento:
            if cambiado:
                continue
            solicitados.update(
                claves_solicitadas.get(clave_evento) or ()
            )
        if not solicitados:
            continue
        fuente_revision, evento_revision = (
            directas[0] if directas else ("", evento.event_id)
        )
        for event_id in sorted(solicitados):
            if event_id in vistos:
                continue
            vistos.add(event_id)
            conflictos.append(
                {
                    "evento": event_id,
                    "fuente": fuente_revision,
                    "evento_revision": evento_revision,
                    "equivalente": (
                        fuente_revision,
                        evento_revision,
                    )
                    != (source_id, event_id),
                    "solicitud_id": solicitud.id,
                    "solicitud_job_id": solicitud.job_id,
                    "otro_trabajo": otro_trabajo,
                    "estado": solicitud.status,
                    "etiqueta": ETIQUETAS_ESTADO.get(
                        solicitud.status, solicitud.status
                    ),
                    "creada_por": (
                        solicitud.created_by.username
                        if solicitud.created_by is not None
                        else ""
                    ),
                    "asignada": (
                        solicitud.assigned_to.username
                        if solicitud.assigned_to is not None
                        else ""
                    ),
                    "origen": "solicitud",
                    "propia": False,
                    "bandeja_usuario": "",
                }
            )
    if incluir_bandeja:
        estados = estados_eventos(
            job_id,
            [source_id],
            user_id,
            excluir_bandeja_user_id=excluir_bandeja_user_id,
        )
        for event_id in event_ids:
            if event_id in vistos:
                continue
            info = estados.get((source_id, event_id))
            if (
                info is None
                or not info.get("activa")
                or info.get("origen") != "bandeja"
            ):
                continue
            conflictos.append(
                {
                    "evento": event_id,
                    "fuente": source_id,
                    "evento_revision": info.get("evento_original", ""),
                    "equivalente": bool(info.get("equivalente")),
                    "solicitud_id": None,
                    "estado": info.get("estado"),
                    "etiqueta": info.get("etiqueta"),
                    "creada_por": info.get("creada_por", ""),
                    "asignada": info.get("asignada", ""),
                    "origen": "bandeja",
                    "propia": bool(info.get("propia")),
                    "bandeja_usuario": info.get("bandeja_usuario", ""),
                }
            )
    return conflictos


def notificar_desde_formulario(valor, defecto: bool = False) -> bool:
    """Interpreta la elección de enviar el correo de notificación.

    Un valor vacío o ausente usa ``defecto``; los formularios envían ``1`` o
    ``0`` de forma explícita.
    """
    if valor is None or not str(valor).strip():
        return bool(defecto)
    return str(valor).strip().lower() in {"1", "true", "on", "si", "sí"}


def leer_notificacion(form, notificar: bool):
    """Copias y adjunto elegidos para el correo de la solicitud."""
    if not notificar:
        return [], False, None
    modo = str(
        current_app.config.get("RCS_NOTIFICACION_MODO", "correo")
    ).strip().lower()
    adjuntar = str(form.get("adjuntar_pdf") or "").strip().lower() in {
        "1",
        "true",
        "on",
        "si",
        "sí",
    }
    if modo == "correo" and not adjuntar:
        return [], adjuntar, "Para notificar debe adjuntar el PDF."

    obligatorias = bool(
        current_app.config.get(
            "RCS_NOTIFICACION_COPIAS_OBLIGATORIAS", False
        )
    )
    agregar = str(form.get("agregar_copias") or "").strip().lower() in {
        "1",
        "true",
        "on",
        "si",
        "sí",
    }
    if not agregar and not obligatorias:
        return [], adjuntar, None

    disponibles = supervisores_con_correo()
    requeridas = min(2, len(disponibles)) if obligatorias else 0
    elegidos = []
    vistos = set()
    for clave in ("cc_1", "cc_2"):
        valor = str(form.get(clave) or "").strip()
        if not valor:
            continue
        try:
            usuario = db.session.get(User, int(valor))
        except (TypeError, ValueError):
            usuario = None
        if (
            usuario is None
            or not usuario.active
            or not str(usuario.email or "").strip()
            or not tiene_rol(usuario, "supervisor")
        ):
            return [], adjuntar, "Seleccione direcciones de copia válidas."
        if usuario.id in vistos:
            return [], adjuntar, "Las direcciones de copia deben ser distintas."
        vistos.add(usuario.id)
        elegidos.append(usuario)
    if len(elegidos) < requeridas:
        mensaje = (
            "Seleccione dos direcciones de copia."
            if requeridas >= 2
            else "Seleccione una dirección de copia."
        )
        return [], adjuntar, mensaje
    return (
        [str(usuario.email).strip() for usuario in elegidos],
        adjuntar,
        None,
    )


def crear_solicitud(
    *,
    job_id: str,
    source_id: str,
    created_by_id: int | None,
    assigned_to_id: int | None,
    note: str,
    notified_at: datetime,
    eventos: list[dict],
    report_path: str,
    report_name: str,
    report_format: str,
    kind: str = "solucion",
    notificar: bool = True,
    email_cc: str = "",
    email_attach_report: bool = False,
    status: str = "notificada",
    email_skipped: bool | None = None,
) -> ReviewRequest:
    """Crea la solicitud y sus eventos; el llamador controla la transacción."""
    solicitud = ReviewRequest(
        job_id=job_id,
        source_id=source_id,
        created_by_id=created_by_id,
        assigned_to_id=assigned_to_id,
        status=status,
        kind=kind,
        note=note or None,
        report_path=report_path,
        report_name=report_name,
        report_format=report_format,
        notified_at=notified_at,
        email_skipped=(
            not notificar if email_skipped is None else bool(email_skipped)
        ),
        email_cc=email_cc or None,
        email_attach_report=bool(email_attach_report),
    )
    db.session.add(solicitud)
    db.session.flush()
    for evento in eventos:
        fila = evento.get("fila")
        if not isinstance(fila, dict):
            fila = {}
        fuente_evento = (
            _texto(fila.get("fuente"))
            or _texto(evento.get("fuente"))
            or _texto(evento.get("source_id"))
            or source_id
        )
        event_id = (
            _texto(evento.get("evento"))
            or _texto(evento.get("event_id"))
            or _texto(fila.get("evento"))
        )
        db.session.add(
            ReviewRequestEvent(
                request_id=solicitud.id,
                source_id=fuente_evento,
                event_id=event_id,
                source_event_id=evento.get("id_evento_fuente", ""),
                fila_catalogo=evento.get("fila_catalogo"),
                event_time=evento.get("fecha_hora", ""),
                latitude=evento.get("latitude"),
                longitude=evento.get("longitude"),
                depth_km=evento.get("depth_km"),
                magnitude=evento.get("magnitude"),
                magnitude_type=evento.get("magnitude_type", ""),
                analyst=evento.get("analista", ""),
                priority=evento.get("prioridad", ""),
                motive=evento.get("motivo", ""),
                ondas=evento.get("ondas") or None,
                fila=evento.get("fila") or None,
            )
        )
    db.session.flush()
    return solicitud
