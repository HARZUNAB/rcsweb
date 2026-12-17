"""Avisos por cambios de solución preferente entre trabajos.

La atribución preferente de un evento de Eventquery se calcula con los datos
del trabajo actual. Este módulo la compara con el último trabajo anterior que
contiene el mismo evento publicado para avisar al revisor cuando la solución
preferente cambió y, si corresponde, destacar que la nueva tiene más fases.

El aviso es solo informativo: no modifica la atribución, la prioridad ni la
publicación, y no crea solicitudes de revisión automáticamente.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from ..models import Job
from ..security import puede_ver_trabajo
from . import indicios
from .analysts import evento_visible, usuario_restringido
from .workspace import ruta_workspace

_CAMPOS_SOLUCION = (
    "analista",
    "fuente",
    "fuente_etiqueta",
    "evento_local",
    "source_event_id",
    "origin_id",
    "fecha_local",
    "lat_local",
    "lon_local",
    "prof_local",
    "mag_local",
    "dt_seg",
    "dist_km",
    "fases_usadas",
    "fases_manuales",
    "fases_automaticas",
    "fases_sin_dato",
    "fases_por_tipo",
    "estaciones_usadas",
)


def _clave_tiempo(valor) -> str:
    return " ".join(
        str(valor or "").replace("T", " ").replace("Z", " ").split()
    )


def _numero(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _entero(valor) -> int | None:
    numero = _numero(valor)
    return int(numero) if numero is not None else None


def _naive(valor: datetime | None) -> datetime | None:
    if valor is None:
        return None
    if valor.tzinfo is not None:
        return valor.astimezone(UTC).replace(tzinfo=None)
    return valor


def _periodos_solapan(actual: Job, anterior: Job) -> bool:
    if not (actual.period_start and actual.period_end):
        return True
    if not (anterior.period_start and anterior.period_end):
        return True
    inicio_actual = _naive(actual.period_start)
    fin_actual = _naive(actual.period_end)
    inicio_anterior = _naive(anterior.period_start)
    fin_anterior = _naive(anterior.period_end)
    return not (
        fin_anterior < inicio_actual or inicio_anterior > fin_actual
    )


def _coords_referencia(info: dict) -> tuple[float | None, float | None]:
    preferente = info.get("preferente") or {}
    return (
        _numero(preferente.get("lat_referencia")),
        _numero(preferente.get("lon_referencia")),
    )


def _emparejar_referencia(
    info_actual: dict,
    refs_anteriores: dict[str, dict],
    por_tiempo: dict[str, list[tuple[str, dict]]],
) -> dict | None:
    """Busca la misma referencia Eventquery en el trabajo anterior.

    No usa el número de fila como identidad porque el catálogo de Eventquery
    puede cambiar de tamaño entre extracciones. Compara fecha/hora y coordenadas
    de la referencia, con una tolerancia pequeña para absorber redondeos.
    """
    tiempo = _clave_tiempo(info_actual.get("fecha_referencia"))
    if not tiempo:
        return None
    lat_actual, lon_actual = _coords_referencia(info_actual)
    candidatos = por_tiempo.get(tiempo) or []
    mejor = None
    mejor_distancia = None
    for clave, info in candidatos:
        lat_anterior, lon_anterior = _coords_referencia(info)
        if (
            lat_actual is not None
            and lon_actual is not None
            and lat_anterior is not None
            and lon_anterior is not None
        ):
            distancia = abs(lat_actual - lat_anterior) + abs(
                lon_actual - lon_anterior
            )
            if distancia > 0.05:
                continue
            if mejor_distancia is None or distancia < mejor_distancia:
                mejor = info
                mejor_distancia = distancia
        elif clave == str(info_actual.get("referencia") or ""):
            return info
    if mejor is not None:
        return mejor
    misma_fila = refs_anteriores.get(str(info_actual.get("referencia") or ""))
    if misma_fila is not None:
        tiempo_anterior = _clave_tiempo(
            misma_fila.get("fecha_referencia")
        )
        if tiempo_anterior == tiempo:
            return misma_fila
    return None


def _clave_solucion(solucion: dict) -> tuple:
    return (
        str(solucion.get("fuente") or ""),
        str(
            solucion.get("source_event_id")
            or solucion.get("evento_local")
            or ""
        ),
        str(solucion.get("origin_id") or ""),
        str(solucion.get("analista") or ""),
    )


def _delta(anterior, actual) -> int | None:
    if anterior is None or actual is None:
        return None
    return int(actual) - int(anterior)


def _clasificar_fases(
    delta_fases: int | None,
    delta_manuales: int | None,
    delta_automaticas: int | None,
) -> str:
    if delta_fases is None:
        return "sin_dato"
    if delta_fases == 0:
        return "sin_mas_fases"
    if delta_fases < 0:
        return "menos_fases"
    if delta_manuales is None and delta_automaticas is None:
        return "sin_dato"
    manuales = delta_manuales or 0
    automaticas = delta_automaticas or 0
    if manuales > 0 and automaticas > 0:
        return "mixta"
    if manuales > 0:
        return "manual"
    if automaticas > 0:
        return "automatica"
    return "sin_dato"


def _texto_fases(solucion: dict) -> str:
    fases = solucion.get("fases_usadas")
    if fases is None:
        return "fases sin dato"
    texto = f"{fases} fases usadas"
    modo = []
    if solucion.get("fases_manuales") is not None:
        modo.append(f"{solucion.get('fases_manuales')} manuales")
    if solucion.get("fases_automaticas") is not None:
        modo.append(f"{solucion.get('fases_automaticas')} automáticas")
    if solucion.get("fases_sin_dato"):
        modo.append(f"{solucion.get('fases_sin_dato')} sin dato")
    if modo:
        texto += f" ({', '.join(modo)})"
    else:
        texto += " (sin detalle manual/automático)"
    return texto


def _resumen_solucion(solucion: dict) -> str:
    dt = _numero(solucion.get("dt_seg"))
    dist = _numero(solucion.get("dist_km"))
    partes = [
        str(solucion.get("analista") or "Sin analista"),
        _texto_fases(solucion),
    ]
    if dt is not None:
        partes.append(f"Δt {dt:.1f} s")
    if dist is not None:
        partes.append(f"{dist:.1f} km")
    return " · ".join(partes)


def _datos_solucion(solucion: dict) -> dict:
    return {campo: solucion.get(campo) for campo in _CAMPOS_SOLUCION}


def _construir_cambio(
    referencia: str,
    anterior: dict,
    actual: dict,
) -> dict:
    delta_fases = _delta(
        anterior.get("fases_usadas"), actual.get("fases_usadas")
    )
    delta_manuales = _delta(
        anterior.get("fases_manuales"), actual.get("fases_manuales")
    )
    delta_automaticas = _delta(
        anterior.get("fases_automaticas"),
        actual.get("fases_automaticas"),
    )
    delta_estaciones = _delta(
        anterior.get("estaciones_usadas"),
        actual.get("estaciones_usadas"),
    )
    clasificacion = _clasificar_fases(
        delta_fases, delta_manuales, delta_automaticas
    )
    anterior_compacto = _datos_solucion(anterior)
    actual_compacto = _datos_solucion(actual)
    mismo_analista = (
        str(anterior.get("analista") or "").strip().lower()
        == str(actual.get("analista") or "").strip().lower()
    )
    mismo_evento_local = (
        str(anterior.get("fuente") or ""),
        str(
            anterior.get("source_event_id")
            or anterior.get("evento_local")
            or ""
        ),
    ) == (
        str(actual.get("fuente") or ""),
        str(
            actual.get("source_event_id")
            or actual.get("evento_local")
            or ""
        ),
    )
    nueva_version = bool(
        mismo_analista
        and mismo_evento_local
        and str(anterior.get("origin_id") or "")
        != str(actual.get("origin_id") or "")
    )
    return {
        "referencia": str(referencia),
        "fila": _entero(referencia),
        "fecha_referencia": (
            actual.get("fecha_referencia")
            or anterior.get("fecha_referencia")
            or ""
        ),
        "anterior": anterior_compacto,
        "actual": actual_compacto,
        "delta_fases": delta_fases,
        "delta_manuales": delta_manuales,
        "delta_automaticas": delta_automaticas,
        "delta_estaciones": delta_estaciones,
        "clasificacion_fases": clasificacion,
        "hay_mas_fases": bool(
            delta_fases is not None and delta_fases > 0
        ),
        "mas_fases_manuales": clasificacion in ("manual", "mixta"),
        "mas_fases_automaticas": clasificacion == "automatica",
        "mismo_analista": mismo_analista,
        "mismo_evento_local": mismo_evento_local,
        "nueva_version": nueva_version,
        "resumen_anterior": _resumen_solucion(anterior),
        "resumen_actual": _resumen_solucion(actual),
        "texto_fases": (
            f"+{delta_fases} fases usadas"
            if delta_fases is not None and delta_fases > 0
            else (
                f"{delta_fases} fases usadas"
                if delta_fases is not None
                else "Sin comparación de fases"
            )
        ),
    }


def comparar_workspaces(
    workspace_actual: Path, workspace_anterior: Path
) -> dict:
    """Compara las atribuciones preferentes de dos trabajos.

    Devuelve las referencias Eventquery que coinciden entre ambos y los
    cambios de solución preferente detectados en el trabajo actual.
    """
    refs_actuales = indicios.atribucion_referencias(
        Path(workspace_actual)
    )
    refs_anteriores = indicios.atribucion_referencias(
        Path(workspace_anterior)
    )
    if not refs_actuales or not refs_anteriores:
        return {"coincidencias": 0, "cambios": []}
    por_tiempo: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for clave, info in refs_anteriores.items():
        tiempo = _clave_tiempo(info.get("fecha_referencia"))
        if tiempo:
            por_tiempo[tiempo].append((str(clave), info))
    coincidencias = 0
    cambios = []
    for clave, info_actual in sorted(
        refs_actuales.items(),
        key=lambda item: (
            _clave_tiempo(item[1].get("fecha_referencia")),
            int(item[0]) if str(item[0]).isdigit() else 1 << 30,
            str(item[0]),
        ),
    ):
        info_anterior = _emparejar_referencia(
            info_actual, refs_anteriores, por_tiempo
        )
        if info_anterior is None:
            continue
        coincidencias += 1
        preferente_anterior = info_anterior.get("preferente")
        preferente_actual = info_actual.get("preferente")
        if not preferente_anterior or not preferente_actual:
            continue
        if _clave_solucion(preferente_anterior) == _clave_solucion(
            preferente_actual
        ):
            continue
        cambios.append(
            _construir_cambio(
                str(clave),
                preferente_anterior,
                preferente_actual,
            )
        )
    return {"coincidencias": coincidencias, "cambios": cambios}


def _resultado_vacio() -> dict:
    return {
        "total": 0,
        "con_mas_fases": 0,
        "con_mas_fases_manuales": 0,
        "con_mas_fases_automaticas": 0,
        "trabajo_anterior": None,
        "cambios": [],
        "por_referencia": {},
    }


def cambios_de_trabajo(job: Job, usuario) -> dict:
    """Cambios de preferente del trabajo respecto al anterior comparable.

    Busca el trabajo finalizado más reciente anterior al actual que contenga
    los mismos eventos de Eventquery y sea visible para el usuario. Si el
    trabajo anterior no tiene coincidencias de referencia, sigue con el
    siguiente.
    """
    if job is None or job.status != "done":
        return _resultado_vacio()
    consulta = Job.query.filter(
        Job.id != job.id, Job.status == "done"
    )
    if job.created_at is not None:
        consulta = consulta.filter(Job.created_at < job.created_at)
    anteriores = consulta.order_by(Job.created_at.desc()).all()
    workspace_actual = ruta_workspace(job.id)
    restringido = usuario_restringido(usuario)
    for anterior in anteriores:
        if not puede_ver_trabajo(anterior, usuario):
            continue
        if not _periodos_solapan(job, anterior):
            continue
        workspace_anterior = ruta_workspace(anterior.id)
        if not any(
            (workspace_anterior / "datos").glob("atribucion_*.csv")
        ):
            continue
        comparacion = comparar_workspaces(
            workspace_actual, workspace_anterior
        )
        if comparacion["coincidencias"] <= 0:
            continue
        cambios = comparacion["cambios"]
        if restringido:
            cambios = [
                cambio
                for cambio in cambios
                if evento_visible(cambio["anterior"], usuario)
                or evento_visible(cambio["actual"], usuario)
            ]
        if not cambios:
            return _resultado_vacio()
        return {
            "total": len(cambios),
            "con_mas_fases": sum(
                1 for cambio in cambios if cambio["hay_mas_fases"]
            ),
            "con_mas_fases_manuales": sum(
                1
                for cambio in cambios
                if cambio["mas_fases_manuales"]
            ),
            "con_mas_fases_automaticas": sum(
                1
                for cambio in cambios
                if cambio["mas_fases_automaticas"]
            ),
            "trabajo_anterior": {
                "id": anterior.id,
                "creado": anterior.created_at,
                "period_start": anterior.period_start,
                "period_end": anterior.period_end,
            },
            "cambios": cambios,
            "por_referencia": {
                cambio["referencia"]: cambio for cambio in cambios
            },
        }
    return _resultado_vacio()


def cambio_para_referencia(
    job: Job, referencia, usuario
) -> dict | None:
    """Aviso de cambio para una fila de Eventquery del trabajo actual."""
    cambios = cambios_de_trabajo(job, usuario)
    return cambios.get("por_referencia", {}).get(str(referencia))


__all__ = [
    "cambio_para_referencia",
    "cambios_de_trabajo",
    "comparar_workspaces",
]
