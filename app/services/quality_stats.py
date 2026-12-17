"""Indicadores históricos del seguimiento de calidad."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import (
    EventCase,
    EventCaseEpisode,
    EventCaseObservation,
    ReviewRequestEvent,
)
from . import review_stats

ESTADOS_EPISODIO = {
    "abierto": "Abierto",
    "pendiente_verificacion": "Pendiente de verificación",
    "confirmado": "Confirmado",
    "discrepancia": "Discrepancia",
    "no_verificable": "No verificable",
}
ESTADOS_OBSERVADO = {
    "actualizado": "Actualizado",
    "despublicado": "Despublicado / ya no aparece",
    "sin_cambios": "Sin cambios",
    "ambiguo": "Ambiguo",
    "no_verificable": "No verificable",
}
ESTADOS_VERIFICACION = {
    "confirmado": "Confirmado",
    "discrepancia": "Discrepancia",
    "pendiente": "Pendiente",
    "ambiguo": "Ambiguo",
    "no_verificable": "No verificable",
}
AGRUPACIONES = review_stats.AGRUPACIONES


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _tasa(parte: int, total: int) -> float | None:
    if total <= 0:
        return None
    return round(parte * 100.0 / total, 1)


def _segundos(inicio, fin) -> float | None:
    if inicio is None or fin is None:
        return None
    if inicio.tzinfo is None and fin.tzinfo is not None:
        inicio = inicio.replace(tzinfo=fin.tzinfo)
    elif fin.tzinfo is None and inicio.tzinfo is not None:
        fin = fin.replace(tzinfo=inicio.tzinfo)
    try:
        valor = (fin - inicio).total_seconds()
    except (TypeError, ValueError):
        return None
    return valor if valor >= 0 else None


def _resumen_tiempos(valores) -> dict:
    limpios = [
        float(valor)
        for valor in valores
        if valor is not None and valor >= 0
    ]
    if not limpios:
        return {"n": 0, "promedio": None, "mediana": None, "p90": None}
    return {
        "n": len(limpios),
        "promedio": sum(limpios) / len(limpios),
        "mediana": statistics.median(limpios),
        "p90": review_stats._percentil(limpios, 0.9),
    }


def _etiqueta_motivo(valor: str) -> str:
    clave = _texto(valor).lower() or "sin_motivo"
    if clave in review_stats.MOTIVOS:
        return review_stats.MOTIVOS[clave]
    return clave.replace("_", " ").capitalize()


def _etiqueta_fuente(valor: str) -> str:
    codigo = _texto(valor)
    if not codigo:
        return "Sin fuente"
    etiqueta = fuentes_manifest.etiqueta(codigo)
    return etiqueta if etiqueta != codigo else codigo


def _ultima_observacion(
    episodio: EventCaseEpisode,
) -> EventCaseObservation | None:
    observaciones = list(episodio.observations or [])
    return observaciones[-1] if observaciones else None


def _motivo_episodio(
    episodio: EventCaseEpisode,
    eventos: dict[int, ReviewRequestEvent],
) -> str:
    snapshot = (
        episodio.snapshot if isinstance(episodio.snapshot, dict) else {}
    )
    valor = _texto(snapshot.get("motive"))
    if not valor:
        evento = eventos.get(episodio.request_event_id)
        if evento is not None:
            valor = _texto(evento.motive)
            if not valor and isinstance(evento.fila, dict):
                valor = _texto(evento.fila.get("motivo"))
    return valor or "sin_motivo"


def _por_estado_episodio(episodios: list[EventCaseEpisode]) -> list[dict]:
    conteos = Counter(
        _texto(episodio.episode_status) or "abierto"
        for episodio in episodios
    )
    total = len(episodios)
    filas = []
    for clave, etiqueta in ESTADOS_EPISODIO.items():
        cantidad = conteos.get(clave, 0)
        filas.append(
            {
                "clave": clave,
                "etiqueta": etiqueta,
                "cantidad": cantidad,
                "porcentaje": _tasa(cantidad, total),
            }
        )
    for clave, cantidad in sorted(conteos.items()):
        if clave in ESTADOS_EPISODIO:
            continue
        filas.append(
            {
                "clave": clave,
                "etiqueta": clave.replace("_", " ").capitalize(),
                "cantidad": cantidad,
                "porcentaje": _tasa(cantidad, total),
            }
        )
    return filas


def _por_observacion(
    episodios: list[EventCaseEpisode], campo: str
) -> list[dict]:
    conteos: Counter[str] = Counter()
    total = 0
    for episodio in episodios:
        observacion = _ultima_observacion(episodio)
        if observacion is None:
            continue
        total += 1
        conteos[_texto(getattr(observacion, campo)) or "sin_estado"] += 1
    etiquetas = (
        ESTADOS_OBSERVADO
        if campo == "observed_status"
        else ESTADOS_VERIFICACION
    )
    orden = list(etiquetas)
    filas = []
    for clave in orden:
        cantidad = conteos.get(clave, 0)
        filas.append(
            {
                "clave": clave,
                "etiqueta": etiquetas[clave],
                "cantidad": cantidad,
                "porcentaje": _tasa(cantidad, total),
            }
        )
    for clave, cantidad in sorted(conteos.items()):
        if clave in etiquetas:
            continue
        filas.append(
            {
                "clave": clave,
                "etiqueta": clave.replace("_", " ").capitalize(),
                "cantidad": cantidad,
                "porcentaje": _tasa(cantidad, total),
            }
        )
    return filas


def _delta(curso: int, anterior: int) -> int | None:
    if not anterior and not curso:
        return None
    return curso - anterior


def _reincidencia_por_caso(
    episodios: list[EventCaseEpisode],
) -> list[dict]:
    agrupados: dict[int, list[EventCaseEpisode]] = defaultdict(list)
    for episodio in episodios:
        agrupados[episodio.case_id].append(episodio)
    filas = []
    for case_id, lista in agrupados.items():
        if len(lista) < 2:
            continue
        caso = lista[0].case or db.session.get(EventCase, case_id)
        requests = sorted(
            {
                episodio.request_id
                for episodio in lista
                if episodio.request_id is not None
            }
        )
        analistas = sorted(
            {
                _texto(episodio.analyst)
                for episodio in lista
                if _texto(episodio.analyst)
            }
        )
        fuentes = sorted(
            {
                _texto(episodio.source_id)
                for episodio in lista
                if _texto(episodio.source_id)
            }
        )
        filas.append(
            {
                "case_id": case_id,
                "evento": (
                    _texto((caso.snapshot or {}).get("event_id"))
                    if caso is not None and isinstance(caso.snapshot, dict)
                    else ""
                )
                or f"caso:{case_id}",
                "fuente": ", ".join(fuentes) or "—",
                "analista": ", ".join(analistas) or "—",
                "episodios": len(lista),
                "solicitudes": requests,
                "estado": (caso.status if caso is not None else "") or "—",
                "local": (
                    f"{caso.local_source_id}:{caso.local_source_event_id}"
                    if caso is not None
                    and caso.local_source_id
                    and caso.local_source_event_id
                    else "—"
                ),
            }
        )
    filas.sort(
        key=lambda fila: (-fila["episodios"], fila["evento"].lower())
    )
    return filas


def _agrupar(
    episodios: list[EventCaseEpisode],
    *,
    clave,
    etiqueta,
) -> list[dict]:
    grupos: dict[str, list[EventCaseEpisode]] = defaultdict(list)
    etiquetas: dict[str, str] = {}
    for episodio in episodios:
        codigo = _texto(clave(episodio)) or "sin_dato"
        etiquetas[codigo] = etiqueta(codigo, episodio)
        grupos[codigo].append(episodio)

    filas = []
    for codigo, lista in grupos.items():
        casos = {episodio.case_id for episodio in lista}
        por_caso = Counter(episodio.case_id for episodio in lista)
        reincidentes = sum(
            1 for cantidad in por_caso.values() if cantidad > 1
        )
        estados = Counter(
            _texto(episodio.episode_status) for episodio in lista
        )
        observados = Counter()
        verificaciones = Counter()
        for episodio in lista:
            observacion = _ultima_observacion(episodio)
            if observacion is None:
                continue
            observados[_texto(observacion.observed_status)] += 1
            verificaciones[_texto(observacion.verification_status)] += 1
        confirmados = estados.get("confirmado", 0)
        discrepancias = estados.get("discrepancia", 0)
        concluyentes = confirmados + discrepancias
        filas.append(
            {
                "clave": codigo,
                "etiqueta": etiquetas[codigo],
                "casos": len(casos),
                "episodios": len(lista),
                "casos_reincidentes": reincidentes,
                "confirmados": confirmados,
                "discrepancias": discrepancias,
                "pendientes": estados.get(
                    "pendiente_verificacion", 0
                ),
                "abiertos": estados.get("abierto", 0),
                "no_verificables": estados.get("no_verificable", 0),
                "actualizados": observados.get("actualizado", 0),
                "despublicados": observados.get("despublicado", 0),
                "sin_cambios": observados.get("sin_cambios", 0),
                "tasa_confirmacion": _tasa(confirmados, concluyentes),
                "tasa_discrepancia": _tasa(discrepancias, concluyentes),
                "porcentaje": _tasa(len(lista), len(episodios)),
            }
        )
    filas.sort(
        key=lambda fila: (
            -fila["episodios"],
            -fila["casos"],
            fila["etiqueta"].lower(),
        )
    )
    return filas


def estadisticas(
    *,
    desde=None,
    hasta=None,
    fuente: str = "",
    analista: str = "",
    revisor: str = "",
    estado: str = "",
    agrupacion: str = "mes",
) -> dict:
    """Calcula indicadores agregados del seguimiento de calidad."""
    fecha_desde = review_stats.parse_fecha(desde)
    fecha_hasta = review_stats.parse_fecha(hasta)
    if fecha_desde and fecha_hasta and fecha_desde > fecha_hasta:
        fecha_desde, fecha_hasta = fecha_hasta, fecha_desde
    agrupacion = agrupacion if agrupacion in AGRUPACIONES else "mes"
    fuente = _texto(fuente)
    analista = _texto(analista)
    revisor = _texto(revisor)
    estado = _texto(estado).lower()
    if estado not in ESTADOS_EPISODIO:
        estado = ""

    consulta = select(EventCaseEpisode).options(
        joinedload(EventCaseEpisode.case),
        selectinload(EventCaseEpisode.observations),
    )
    if fuente:
        consulta = consulta.where(EventCaseEpisode.source_id == fuente)
    if analista:
        consulta = consulta.where(EventCaseEpisode.analyst == analista)
    if revisor:
        consulta = consulta.where(
            EventCaseEpisode.created_by_username == revisor
        )
    if estado:
        consulta = consulta.where(
            EventCaseEpisode.episode_status == estado
        )
    if fecha_desde:
        consulta = consulta.where(
            EventCaseEpisode.opened_at
            >= datetime.combine(fecha_desde, time.min, tzinfo=UTC)
        )
    if fecha_hasta:
        consulta = consulta.where(
            EventCaseEpisode.opened_at
            < datetime.combine(
                fecha_hasta + timedelta(days=1), time.min, tzinfo=UTC
            )
        )
    consulta = consulta.order_by(
        EventCaseEpisode.opened_at.desc(), EventCaseEpisode.id.desc()
    )
    episodios = db.session.execute(consulta).scalars().unique().all()
    request_event_ids = {
        episodio.request_event_id
        for episodio in episodios
        if episodio.request_event_id is not None
    }
    eventos = {}
    if request_event_ids:
        eventos = {
            evento.id: evento
            for evento in db.session.execute(
                select(ReviewRequestEvent).where(
                    ReviewRequestEvent.id.in_(request_event_ids)
                )
            )
            .scalars()
            .all()
        }

    observaciones: list[EventCaseObservation] = []
    tiempos: list[float] = []
    for episodio in episodios:
        for observacion in episodio.observations or []:
            observaciones.append(observacion)
        observacion = _ultima_observacion(episodio)
        if observacion is not None:
            segundos = _segundos(
                episodio.closed_at,
                observacion.verification_job_created_at
                or observacion.observed_at,
            )
            if segundos is not None:
                tiempos.append(segundos)

    casos_ids = {episodio.case_id for episodio in episodios}
    por_caso = Counter(episodio.case_id for episodio in episodios)
    casos_reincidentes = sum(
        1 for cantidad in por_caso.values() if cantidad > 1
    )
    estados = Counter(
        _texto(episodio.episode_status) or "abierto"
        for episodio in episodios
    )
    verificaciones = Counter()
    observados = Counter()
    for episodio in episodios:
        observacion = _ultima_observacion(episodio)
        if observacion is None:
            continue
        verificaciones[_texto(observacion.verification_status)] += 1
        observados[_texto(observacion.observed_status)] += 1

    confirmados = estados.get("confirmado", 0)
    discrepancias = estados.get("discrepancia", 0)
    pendientes = estados.get("pendiente_verificacion", 0)
    abiertos = estados.get("abierto", 0)
    concluyentes = confirmados + discrepancias
    observaciones_total = len(observaciones)

    por_analista = _agrupar(
        episodios,
        clave=lambda episodio: episodio.analyst,
        etiqueta=lambda codigo, _episodio: (
            codigo if codigo != "sin_dato" else "Sin analista"
        ),
    )
    por_revisor = _agrupar(
        episodios,
        clave=lambda episodio: episodio.created_by_username,
        etiqueta=lambda codigo, _episodio: (
            codigo if codigo != "sin_dato" else "Sin revisor"
        ),
    )
    por_fuente = _agrupar(
        episodios,
        clave=lambda episodio: episodio.source_id,
        etiqueta=lambda codigo, _episodio: (
            _etiqueta_fuente(codigo) if codigo != "sin_dato" else "Sin fuente"
        ),
    )
    por_motivo = _agrupar(
        episodios,
        clave=lambda episodio: _motivo_episodio(episodio, eventos),
        etiqueta=lambda codigo, _episodio: _etiqueta_motivo(codigo),
    )

    tendencia: dict[str, dict] = defaultdict(
        lambda: {
            "episodios": 0,
            "confirmados": 0,
            "discrepancias": 0,
            "pendientes": 0,
        }
    )
    for episodio in episodios:
        clave = review_stats._clave_periodo(
            episodio.opened_at or episodio.created_at, agrupacion
        )
        if not clave:
            continue
        datos = tendencia[clave]
        datos["episodios"] += 1
        estado_episodio = _texto(episodio.episode_status)
        if estado_episodio == "confirmado":
            datos["confirmados"] += 1
        elif estado_episodio == "discrepancia":
            datos["discrepancias"] += 1
        elif estado_episodio == "pendiente_verificacion":
            datos["pendientes"] += 1
    filas_tendencia = [
        {"periodo": periodo, **valores}
        for periodo, valores in sorted(
            tendencia.items(), key=lambda item: item[0], reverse=True
        )
    ]

    reincidentes_todos = _reincidencia_por_caso(episodios)
    reincidentes = reincidentes_todos[:20]
    return {
        "filtros": {
            "desde": fecha_desde.isoformat() if fecha_desde else "",
            "hasta": fecha_hasta.isoformat() if fecha_hasta else "",
            "fuente": fuente,
            "analista": analista,
            "revisor": revisor,
            "estado": estado,
            "agrupacion": agrupacion,
        },
        "resumen": {
            "casos": len(casos_ids),
            "episodios": len(episodios),
            "casos_reincidentes": casos_reincidentes,
            "abiertos": abiertos,
            "pendientes": pendientes,
            "confirmados": confirmados,
            "discrepancias": discrepancias,
            "observaciones": observaciones_total,
            "tasa_confirmacion": _tasa(confirmados, concluyentes),
            "tasa_discrepancia": _tasa(discrepancias, concluyentes),
        },
        "tiempos": {
            "verificacion": _resumen_tiempos(tiempos),
        },
        "histogramas": {
            "verificacion": review_stats._histograma_tiempos(tiempos),
        },
        "por_estado": _por_estado_episodio(episodios),
        "por_observado": _por_observacion(
            episodios, "observed_status"
        ),
        "por_verificacion": _por_observacion(
            episodios, "verification_status"
        ),
        "por_analista": por_analista,
        "por_revisor": por_revisor,
        "por_fuente": por_fuente,
        "por_motivo": por_motivo,
        "reincidentes": reincidentes,
        "reincidentes_total": len(reincidentes_todos),
        "tendencia": filas_tendencia,
    }


def opciones_filtros() -> dict:
    """Opciones disponibles para los selectores del panel."""
    episodios = (
        db.session.execute(select(EventCaseEpisode)).scalars().all()
    )
    fuentes = sorted({episodio.source_id for episodio in episodios if episodio.source_id})
    analistas = sorted(
        {episodio.analyst for episodio in episodios if episodio.analyst}
    )
    revisores = sorted(
        {
            episodio.created_by_username
            for episodio in episodios
            if episodio.created_by_username
        }
    )
    return {
        "fuentes": [
            {"id": codigo, "etiqueta": _etiqueta_fuente(codigo)}
            for codigo in fuentes
        ],
        "analistas": [
            {"id": codigo, "etiqueta": codigo} for codigo in analistas
        ],
        "revisores": [
            {"id": codigo, "etiqueta": codigo} for codigo in revisores
        ],
        "estados": [
            {"id": clave, "etiqueta": etiqueta}
            for clave, etiqueta in ESTADOS_EPISODIO.items()
        ],
        "agrupaciones": [
            {"id": clave, "etiqueta": etiqueta}
            for clave, etiqueta in AGRUPACIONES.items()
        ],
    }
