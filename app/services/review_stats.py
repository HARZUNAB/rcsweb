"""Estadísticas de solicitudes de revisión para gestión y mejora continua."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, or_
from sqlalchemy.orm import joinedload, selectinload

from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import ReviewRequest
from ..security import alcance_total
from . import formatting

ESTADOS = {
    "borrador": "Borrador",
    "notificada": "Notificada",
    "en_proceso": "En proceso",
    "cerrada": "Cerrada",
}
KINDS = {
    "solucion": "Solución local",
    "publicacion": "Publicación",
    "mixta": "Mixta",
}
MOTIVOS = {
    "fase": "Inconsistencia de fases",
    "fases": "Inconsistencia de fases",
    "picks": "Estaciones cercanas sin aportar",
    "ambas": "Localización y fases",
    "origen_alternativo": "Solución alternativa con más fases",
    "publicacion": "Revisión de publicación",
    "paneles": "Solución local desde Paneles",
    "sin_motivo": "Sin motivo registrado",
}
AGRUPACIONES = {"mes": "Mes", "semana": "Semana"}


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def parse_fecha(valor) -> date | None:
    """Convierte fecha, datetime o texto ISO YYYY-MM-DD a ``date``."""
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


def entero_o_none(valor) -> int | None:
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _consulta_visible(usuario=None):
    consulta = db.select(ReviewRequest)
    if usuario is not None and not alcance_total(usuario):
        consulta = consulta.where(
            or_(
                ReviewRequest.created_by_id == usuario.id,
                and_(
                    ReviewRequest.status != "borrador",
                    ReviewRequest.assigned_to_id == usuario.id,
                ),
            )
        )
    return consulta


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


def _percentil(valores: list[float], proporcion: float) -> float:
    ordenados = sorted(valores)
    if len(ordenados) == 1:
        return ordenados[0]
    posicion = (len(ordenados) - 1) * proporcion
    inferior = int(posicion)
    superior = min(inferior + 1, len(ordenados) - 1)
    fraccion = posicion - inferior
    return (
        ordenados[inferior] * (1 - fraccion)
        + ordenados[superior] * fraccion
    )


def _resumen_tiempos(valores) -> dict:
    limpios = [float(v) for v in valores if v is not None and v >= 0]
    if not limpios:
        return {"n": 0, "promedio": None, "mediana": None, "p90": None}
    return {
        "n": len(limpios),
        "promedio": sum(limpios) / len(limpios),
        "mediana": statistics.median(limpios),
        "p90": _percentil(limpios, 0.9),
    }


def formatear_duracion(segundos) -> str:
    if segundos is None:
        return "—"
    total = max(0, int(round(float(segundos))))
    if total < 60:
        return f"{total} s"
    minutos = total // 60
    if minutos < 60:
        return f"{minutos} min"
    horas = minutos // 60
    if horas < 24:
        resto = minutos % 60
        return f"{horas} h {resto} min" if resto else f"{horas} h"
    dias = horas // 24
    resto_h = horas % 24
    return f"{dias} d {resto_h} h" if resto_h else f"{dias} d"


def _estado(solicitud: ReviewRequest) -> str:
    return _texto(solicitud.status).lower()


def _fue_aceptada(solicitud: ReviewRequest) -> bool:
    return bool(
        solicitud.accepted_at is not None
        or _estado(solicitud) in ("en_proceso", "cerrada")
    )


def _fue_cerrada(solicitud: ReviewRequest) -> bool:
    return _estado(solicitud) == "cerrada" or solicitud.closed_at is not None


def _tasa(parte: int, total: int) -> float | None:
    if total <= 0:
        return None
    return round(parte * 100.0 / total, 1)


def _etiqueta_motivo(valor) -> str:
    clave = _texto(valor).lower() or "sin_motivo"
    if clave in MOTIVOS:
        return MOTIVOS[clave]
    return clave.replace("_", " ").capitalize()


def _motivo_evento(evento) -> str:
    valor = _texto(evento.motive)
    if not valor and isinstance(evento.fila, dict):
        valor = _texto(evento.fila.get("motivo"))
    return valor or "sin_motivo"


def _etiqueta_kind(valor) -> str:
    clave = _texto(valor).lower() or "solucion"
    return KINDS.get(clave, clave.capitalize())


def _valores_tiempos(solicitudes: list[ReviewRequest]) -> dict:
    return {
        "aceptacion": [
            valor
            for s in solicitudes
            if (valor := _segundos(s.notified_at, s.accepted_at))
            is not None
        ],
        "resolucion": [
            valor
            for s in solicitudes
            if (valor := _segundos(s.accepted_at, s.closed_at))
            is not None
        ],
        "ciclo": [
            valor
            for s in solicitudes
            if (valor := _segundos(s.notified_at, s.closed_at))
            is not None
        ],
    }


BUCKETS_TIEMPO = (
    ("< 1 h", 0, 3600),
    ("1–4 h", 3600, 4 * 3600),
    ("4–12 h", 4 * 3600, 12 * 3600),
    ("12 h–1 d", 12 * 3600, 24 * 3600),
    ("1–3 d", 24 * 3600, 3 * 24 * 3600),
    ("> 3 d", 3 * 24 * 3600, None),
)


def _histograma_tiempos(valores) -> list[dict]:
    conteos = {etiqueta: 0 for etiqueta, _inicio, _fin in BUCKETS_TIEMPO}
    total = 0
    for valor in valores or []:
        if valor is None or valor < 0:
            continue
        total += 1
        for etiqueta, inicio, fin in BUCKETS_TIEMPO:
            if valor >= inicio and (fin is None or valor < fin):
                conteos[etiqueta] += 1
                break
    return [
        {
            "etiqueta": etiqueta,
            "desde": inicio,
            "hasta": fin,
            "cantidad": conteos[etiqueta],
            "porcentaje": _tasa(conteos[etiqueta], total),
        }
        for etiqueta, inicio, fin in BUCKETS_TIEMPO
    ]


def _resumen_grupo(
    solicitudes: list[ReviewRequest],
    tiempos: dict | None = None,
) -> dict:
    total = len(solicitudes)
    estados = Counter(_estado(s) for s in solicitudes)
    enviadas = total - estados.get("borrador", 0)
    aceptadas = sum(1 for s in solicitudes if _fue_aceptada(s))
    cerradas = sum(1 for s in solicitudes if _fue_cerrada(s))
    eventos = sum(len(s.events or []) for s in solicitudes)
    tiempos = tiempos or _valores_tiempos(solicitudes)
    return {
        "solicitudes": total,
        "eventos": eventos,
        "borradores": estados.get("borrador", 0),
        "notificadas": estados.get("notificada", 0),
        "en_proceso": estados.get("en_proceso", 0),
        "cerradas": estados.get("cerrada", 0),
        "enviadas": enviadas,
        "aceptadas": aceptadas,
        "tasa_aceptacion": _tasa(aceptadas, enviadas),
        "tasa_cierre": _tasa(cerradas, enviadas),
        "aceptacion": _resumen_tiempos(tiempos["aceptacion"]),
        "resolucion": _resumen_tiempos(tiempos["resolucion"]),
        "ciclo": _resumen_tiempos(tiempos["ciclo"]),
    }


def _clave_periodo(valor, agrupacion: str) -> str:
    if valor is None:
        return ""
    if agrupacion == "semana":
        iso = valor.isocalendar()
        return f"{iso.year}-S{iso.week:02d}"
    return valor.strftime("%Y-%m")


def _con_porcentaje(
    filas: list[dict], campo: str, total: int
) -> list[dict]:
    for fila in filas:
        fila["porcentaje"] = _tasa(int(fila.get(campo) or 0), total)
    return filas


def estadisticas(
    *,
    usuario=None,
    desde=None,
    hasta=None,
    job_id: str = "",
    analista_id: int | None = None,
    creador_id: int | None = None,
    fuente: str = "",
    kind: str = "",
    estado: str = "",
    agrupacion: str = "mes",
) -> dict:
    """Calcula indicadores agregados de las solicitudes visibles."""
    fecha_desde = parse_fecha(desde)
    fecha_hasta = parse_fecha(hasta)
    if fecha_desde and fecha_hasta and fecha_desde > fecha_hasta:
        fecha_desde, fecha_hasta = fecha_hasta, fecha_desde
    agrupacion = agrupacion if agrupacion in AGRUPACIONES else "mes"
    job_id = _texto(job_id)
    fuente = _texto(fuente)
    kind = _texto(kind).lower()
    if kind not in KINDS:
        kind = ""
    estado = _texto(estado).lower()
    if estado not in ESTADOS:
        estado = ""

    consulta = _consulta_visible(usuario).options(
        selectinload(ReviewRequest.events),
        joinedload(ReviewRequest.created_by),
        joinedload(ReviewRequest.assigned_to),
    )
    if job_id:
        consulta = consulta.where(ReviewRequest.job_id == job_id)
    if analista_id is not None:
        consulta = consulta.where(
            ReviewRequest.assigned_to_id == analista_id
        )
    if creador_id is not None:
        consulta = consulta.where(
            ReviewRequest.created_by_id == creador_id
        )
    if fuente:
        consulta = consulta.where(ReviewRequest.source_id == fuente)
    if kind:
        consulta = consulta.where(ReviewRequest.kind == kind)
    if estado:
        consulta = consulta.where(ReviewRequest.status == estado)
    if fecha_desde:
        consulta = consulta.where(
            ReviewRequest.notified_at
            >= datetime.combine(fecha_desde, time.min, tzinfo=UTC)
        )
    if fecha_hasta:
        consulta = consulta.where(
            ReviewRequest.notified_at
            < datetime.combine(
                fecha_hasta + timedelta(days=1), time.min, tzinfo=UTC
            )
        )
    consulta = consulta.order_by(
        ReviewRequest.notified_at.desc(), ReviewRequest.id.desc()
    )
    solicitudes = db.session.execute(consulta).scalars().all()

    tiempos_solicitudes = _valores_tiempos(solicitudes)
    resumen = _resumen_grupo(solicitudes, tiempos_solicitudes)
    por_estado = Counter(_estado(s) for s in solicitudes)
    eventos = [evento for s in solicitudes for evento in (s.events or [])]

    resultados = {
        "eventos_total": len(eventos),
        "eventos_actualizados": sum(
            1 for e in eventos if e.parameters_changed
        ),
        "eventos_despublicados": sum(1 for e in eventos if e.unpublished),
        "eventos_con_url": sum(1 for e in eventos if e.updated_url),
        "eventos_con_observacion": sum(
            1 for e in eventos if e.observation
        ),
        "eventos_modificados": sum(
            1
            for e in eventos
            if e.parameters_changed or e.unpublished
        ),
    }

    filas_estado = []
    for clave, etiqueta in ESTADOS.items():
        if clave in por_estado or clave in ESTADOS:
            filas_estado.append(
                {
                    "clave": clave,
                    "etiqueta": etiqueta,
                    "solicitudes": por_estado.get(clave, 0),
                }
            )
    for clave, valor in sorted(por_estado.items()):
        if clave not in ESTADOS:
            filas_estado.append(
                {
                    "clave": clave,
                    "etiqueta": clave.capitalize() or "Sin estado",
                    "solicitudes": valor,
                }
            )
    _con_porcentaje(filas_estado, "solicitudes", len(solicitudes))

    por_kind: dict[str, dict] = {}
    for solicitud in solicitudes:
        etiqueta = _etiqueta_kind(solicitud.kind)
        datos = por_kind.setdefault(
            etiqueta, {"etiqueta": etiqueta, "solicitudes": 0, "eventos": 0}
        )
        datos["solicitudes"] += 1
        datos["eventos"] += len(solicitud.events or [])
    filas_kind = _con_porcentaje(
        sorted(por_kind.values(), key=lambda x: (-x["solicitudes"], x["etiqueta"])),
        "solicitudes",
        len(solicitudes),
    )

    por_motivo: dict[str, dict] = {}
    for solicitud in solicitudes:
        for evento in solicitud.events or []:
            etiqueta = _etiqueta_motivo(_motivo_evento(evento))
            datos = por_motivo.setdefault(
                etiqueta,
                {
                    "etiqueta": etiqueta,
                    "eventos": 0,
                    "solicitudes": set(),
                },
            )
            datos["eventos"] += 1
            datos["solicitudes"].add(solicitud.id)
    filas_motivo = [
        {
            "etiqueta": datos["etiqueta"],
            "eventos": datos["eventos"],
            "solicitudes": len(datos["solicitudes"]),
        }
        for datos in por_motivo.values()
    ]
    filas_motivo = _con_porcentaje(
        sorted(filas_motivo, key=lambda x: (-x["eventos"], x["etiqueta"])),
        "eventos",
        len(eventos),
    )

    por_prioridad = Counter(
        _texto(evento.priority)
        or (
            _texto(evento.fila.get("prioridad"))
            if isinstance(evento.fila, dict)
            else ""
        )
        or "Sin prioridad"
        for evento in eventos
    )
    filas_prioridad = _con_porcentaje(
        [
            {"etiqueta": etiqueta, "eventos": cantidad}
            for etiqueta, cantidad in sorted(
                por_prioridad.items(), key=lambda x: (-x[1], x[0])
            )
        ],
        "eventos",
        len(eventos),
    )

    por_indicador: dict[str, int] = Counter()
    for evento in eventos:
        fila = evento.fila if isinstance(evento.fila, dict) else {}
        texto = _texto(fila.get("tipos_indicio"))
        for parte in texto.split(","):
            clave = _texto(parte)
            if clave:
                por_indicador[formatting.tipo_indicio_texto(clave)] += 1
    filas_indicador = _con_porcentaje(
        [
            {"etiqueta": etiqueta, "eventos": cantidad}
            for etiqueta, cantidad in sorted(
                por_indicador.items(), key=lambda x: (-x[1], x[0])
            )
        ],
        "eventos",
        len(eventos),
    )

    grupos_analista: dict[object, list[ReviewRequest]] = defaultdict(list)
    for solicitud in solicitudes:
        grupos_analista[solicitud.assigned_to_id].append(solicitud)
    filas_analista = []
    for analista_id_grupo, lista in grupos_analista.items():
        propietario = lista[0].assigned_to
        nombre = propietario.username if propietario else "Sin asignar"
        fila = {
            "analista_id": analista_id_grupo,
            "analista": nombre,
            **_resumen_grupo(lista),
        }
        filas_analista.append(fila)
    filas_analista.sort(
        key=lambda x: (-x["solicitudes"], x["analista"].lower())
    )

    grupos_creador: dict[object, list[ReviewRequest]] = defaultdict(list)
    for solicitud in solicitudes:
        grupos_creador[solicitud.created_by_id].append(solicitud)
    filas_creador = []
    for creador_id_grupo, lista in grupos_creador.items():
        propietario = lista[0].created_by
        nombre = propietario.username if propietario else "Sin creador"
        resumen_creador = _resumen_grupo(lista)
        filas_creador.append(
            {
                "creador_id": creador_id_grupo,
                "creador": nombre,
                "solicitudes": resumen_creador["solicitudes"],
                "eventos": resumen_creador["eventos"],
                "cerradas": resumen_creador["cerradas"],
                "tasa_cierre": resumen_creador["tasa_cierre"],
            }
        )
    filas_creador.sort(
        key=lambda x: (-x["solicitudes"], x["creador"].lower())
    )

    grupos_trabajo: dict[str, list[ReviewRequest]] = defaultdict(list)
    for solicitud in solicitudes:
        grupos_trabajo[solicitud.job_id].append(solicitud)
    filas_trabajo = []
    for job, lista in grupos_trabajo.items():
        resumen_job = _resumen_grupo(lista)
        filas_trabajo.append(
            {
                "job_id": job,
                "trabajo": f"{job[:8]}",
                "solicitudes": resumen_job["solicitudes"],
                "eventos": resumen_job["eventos"],
                "cerradas": resumen_job["cerradas"],
                "tasa_cierre": resumen_job["tasa_cierre"],
            }
        )
    filas_trabajo.sort(
        key=lambda x: (-x["solicitudes"], x["trabajo"])
    )

    tendencia: dict[str, dict] = defaultdict(
        lambda: {
            "notificadas": 0,
            "aceptadas": 0,
            "cerradas": 0,
            "eventos": 0,
        }
    )
    for solicitud in solicitudes:
        clave = _clave_periodo(solicitud.notified_at, agrupacion)
        if clave:
            tendencia[clave]["notificadas"] += 1
            tendencia[clave]["eventos"] += len(solicitud.events or [])
        if solicitud.accepted_at is not None:
            clave_aceptada = _clave_periodo(
                solicitud.accepted_at, agrupacion
            )
            if clave_aceptada:
                tendencia[clave_aceptada]["aceptadas"] += 1
        if solicitud.closed_at is not None:
            clave_cerrada = _clave_periodo(
                solicitud.closed_at, agrupacion
            )
            if clave_cerrada:
                tendencia[clave_cerrada]["cerradas"] += 1
    filas_tendencia = [
        {"periodo": periodo, **valores}
        for periodo, valores in sorted(
            tendencia.items(), key=lambda item: item[0], reverse=True
        )
    ]

    return {
        "filtros": {
            "desde": fecha_desde.isoformat() if fecha_desde else "",
            "hasta": fecha_hasta.isoformat() if fecha_hasta else "",
            "trabajo": job_id,
            "analista_id": analista_id,
            "creador_id": creador_id,
            "fuente": fuente,
            "kind": kind,
            "estado": estado,
            "agrupacion": agrupacion,
        },
        "resumen": resumen,
        "resultados": resultados,
        "tiempos": {
            "aceptacion": resumen["aceptacion"],
            "resolucion": resumen["resolucion"],
            "ciclo": resumen["ciclo"],
        },
        "histogramas": {
            "aceptacion": _histograma_tiempos(
                tiempos_solicitudes["aceptacion"]
            ),
            "resolucion": _histograma_tiempos(
                tiempos_solicitudes["resolucion"]
            ),
        },
        "por_estado": filas_estado,
        "por_kind": filas_kind,
        "por_motivo": filas_motivo,
        "por_prioridad": filas_prioridad,
        "por_indicador": filas_indicador,
        "por_analista": filas_analista,
        "por_creador": filas_creador,
        "por_trabajo": filas_trabajo,
        "tendencia": filas_tendencia,
    }


def opciones_filtros(usuario=None) -> dict:
    """Opciones disponibles para los selectores del panel."""
    consulta = _consulta_visible(usuario).options(
        joinedload(ReviewRequest.assigned_to),
        joinedload(ReviewRequest.created_by),
    )
    solicitudes = db.session.execute(consulta).scalars().all()
    trabajos = {}
    analistas = {}
    creadores = {}
    fuentes = set()
    kinds = set()
    for solicitud in solicitudes:
        if solicitud.job_id:
            trabajos[solicitud.job_id] = solicitud.job_id[:8]
        if solicitud.assigned_to_id is not None and solicitud.assigned_to:
            analistas[solicitud.assigned_to_id] = (
                solicitud.assigned_to.username
            )
        if solicitud.created_by_id is not None and solicitud.created_by:
            creadores[solicitud.created_by_id] = (
                solicitud.created_by.username
            )
        if solicitud.source_id:
            fuentes.add(solicitud.source_id)
        if solicitud.kind:
            kinds.add(_texto(solicitud.kind).lower())
    return {
        "trabajos": [
            {"id": job, "etiqueta": etiqueta}
            for job, etiqueta in sorted(
                trabajos.items(), key=lambda item: item[1]
            )
        ],
        "analistas": [
            {"id": ident, "etiqueta": nombre}
            for ident, nombre in sorted(
                analistas.items(), key=lambda item: item[1].lower()
            )
        ],
        "creadores": [
            {"id": ident, "etiqueta": nombre}
            for ident, nombre in sorted(
                creadores.items(), key=lambda item: item[1].lower()
            )
        ],
        "fuentes": [
            {
                "id": codigo,
                "etiqueta": fuentes_manifest.etiqueta(codigo),
            }
            for codigo in sorted(fuentes)
        ],
        "kinds": [
            {"id": codigo, "etiqueta": KINDS[codigo]}
            for codigo in KINDS
            if codigo in kinds
        ],
        "estados": [
            {"id": codigo, "etiqueta": etiqueta}
            for codigo, etiqueta in ESTADOS.items()
        ],
        "agrupaciones": [
            {"id": codigo, "etiqueta": etiqueta}
            for codigo, etiqueta in AGRUPACIONES.items()
        ],
    }
