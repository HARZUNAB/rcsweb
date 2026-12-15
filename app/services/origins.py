"""Comparación entre la solución preferida de SeisComp y sus alternativas.

La app sigue usando la solución preferida como solución del evento. Esta capa
solo detecta si otro origen del mismo evento usó más fases y lo deja disponible
para mostrarlo y para solicitar revisión.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..domain.catalogs import canonical

UMBRAL_DIFERENCIA_MEDIA = 4
MOTIVO = "origen_alternativo"
TEXTO_MOTIVO = "Solución disponible con más datos"


def _entero(valor) -> int:
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


def _flotante(valor) -> float | None:
    try:
        return None if valor in (None, "") else float(valor)
    except (TypeError, ValueError):
        return None


def _orden_alternativa(origen: dict) -> tuple:
    """Más fases usadas, luego más estaciones, luego menor RMS."""
    rms = _flotante(origen.get("rms"))
    return (
        -_entero(origen.get("used_phase_count")),
        -_entero(origen.get("used_station_count")),
        rms if rms is not None else float("inf"),
        str(origen.get("origin_id") or ""),
    )


def _datos(origen: dict | None) -> dict | None:
    if origen is None:
        return None
    return {
        "origin_id": str(origen.get("origin_id") or ""),
        "is_preferred": bool(origen.get("is_preferred")),
        "event_time": origen.get("event_time") or "",
        "latitude": origen.get("latitude"),
        "longitude": origen.get("longitude"),
        "depth_km": origen.get("depth_km"),
        "used_phase_count": _entero(origen.get("used_phase_count")),
        "used_station_count": _entero(origen.get("used_station_count")),
        "associated_phase_count": _entero(
            origen.get("associated_phase_count")
        ),
        "rms": origen.get("rms"),
        "azimuthal_gap": origen.get("azimuthal_gap"),
        "evaluation_status": origen.get("evaluation_status") or "",
        "evaluation_mode": origen.get("evaluation_mode") or "",
        "agency": origen.get("agency") or "",
        "operator": origen.get("operator") or "",
        "region": origen.get("region") or "",
        "magnitude": origen.get("magnitude"),
        "magnitude_type": origen.get("magnitude_type") or "",
        "magnitude_station_count": _entero(
            origen.get("magnitude_station_count")
        ),
        "magnitude_status": origen.get("magnitude_status") or "",
        "magnitude_author": origen.get("magnitude_author") or "",
        "magnitudes": origen.get("magnitudes") or "",
    }


def comparar(origenes: list[dict]) -> dict[str, dict]:
    """Agrupa por evento y compara la preferida con la mejor alternativa."""
    por_evento: dict[str, list[dict]] = defaultdict(list)
    for origen in origenes:
        event_id = str(origen.get("event_id") or "")
        if event_id:
            por_evento[event_id].append(origen)

    resultado: dict[str, dict] = {}
    for event_id, lista in por_evento.items():
        preferidas = [
            origen for origen in lista if origen.get("is_preferred")
        ]
        preferida = preferidas[0] if preferidas else None
        alternativas = [
            origen for origen in lista if not origen.get("is_preferred")
        ]
        alternativas.sort(key=_orden_alternativa)
        mejor = alternativas[0] if alternativas else None
        fase_preferida = _entero(
            (preferida or {}).get("used_phase_count")
        )
        fase_mejor = _entero((mejor or {}).get("used_phase_count"))
        estacion_preferida = _entero(
            (preferida or {}).get("used_station_count")
        )
        estacion_mejor = _entero((mejor or {}).get("used_station_count"))
        delta_fases = (
            fase_mejor - fase_preferida if preferida and mejor else 0
        )
        delta_estaciones = (
            estacion_mejor - estacion_preferida
            if preferida and mejor
            else 0
        )
        tiene_mejor = bool(preferida and mejor and delta_fases > 0)
        mejor_modo = (
            str((mejor or {}).get("evaluation_mode") or "").strip().lower()
        )
        mejor_manual = bool(tiene_mejor and mejor_modo == "manual")
        manuales_mejores = [
            origen
            for origen in alternativas
            if _entero(origen.get("used_phase_count")) > fase_preferida
            and str(origen.get("evaluation_mode") or "").strip().lower()
            == "manual"
        ]
        hay_alternativa_manual = bool(manuales_mejores)
        if not tiene_mejor:
            texto_alerta = ""
        elif mejor_manual:
            texto_alerta = (
                "La alternativa con más fases es manual "
                f"(+{delta_fases} fases)."
            )
        elif hay_alternativa_manual:
            texto_alerta = (
                "La mejor alternativa es automática; también hay una "
                "solución manual con más fases."
            )
        else:
            texto_alerta = (
                "La alternativa con más fases es automática "
                f"(+{delta_fases} fases)."
            )
        resultado[event_id] = {
            "event_id": event_id,
            "preferida": _datos(preferida),
            "mejor_alternativa": _datos(mejor),
            "alternativas": [_datos(origen) for origen in alternativas],
            "n_origenes": len(lista),
            "n_alternativas": len(alternativas),
            "delta_fases": delta_fases,
            "delta_estaciones": delta_estaciones,
            "tiene_alternativa_mejor": tiene_mejor,
            "mejor_es_manual": mejor_manual,
            "hay_alternativa_manual": hay_alternativa_manual,
            "n_alternativas_manuales": len(manuales_mejores),
            "texto_alerta": texto_alerta,
            "prioridad": (
                "Media"
                if tiene_mejor and delta_fases >= UMBRAL_DIFERENCIA_MEDIA
                else "Informativa"
            ),
            "motivo": MOTIVO,
            "texto_motivo": TEXTO_MOTIVO,
        }
    return resultado


def leer(
    workspace: Path,
    source_id: str = "seiscomp",
) -> dict[str, dict]:
    """Lee la extensión de orígenes y devuelve el índice por evento."""
    return comparar(canonical.leer_origenes(workspace, source_id))


def resumen(
    workspace: Path,
    source_id: str = "seiscomp",
    comparaciones: dict[str, dict] | None = None,
) -> dict:
    """Conteos para el trabajo y los paneles."""
    if comparaciones is None:
        comparaciones = leer(workspace, source_id)
    con_mejor = [
        item
        for item in comparaciones.values()
        if item.get("tiene_alternativa_mejor")
    ]
    return {
        "eventos_con_origenes": len(comparaciones),
        "eventos_con_alternativa_mejor": len(con_mejor),
        "eventos_prioridad_media": sum(
            1 for item in con_mejor if item.get("prioridad") == "Media"
        ),
        "eventos": comparaciones,
    }


def para_fila(
    comparaciones: dict[str, dict],
    event_id: str,
) -> dict | None:
    """Datos de comparación listos para anotar una fila del catálogo."""
    item = comparaciones.get(str(event_id or ""))
    if item is None:
        return None
    mejor = item.get("mejor_alternativa") or {}
    preferida = item.get("preferida") or {}
    return {
        **item,
        "etiqueta": (
            f"Sí (+{item['delta_fases']} fases)"
            if item.get("tiene_alternativa_mejor")
            else "—"
        ),
        "resumen": (
            f"Preferida {preferida.get('used_phase_count', 0)} fases"
            f" · alternativa {mejor.get('used_phase_count', 0)} fases"
            if item.get("tiene_alternativa_mejor")
            else ""
        ),
    }


def filas_para_revision(
    comparaciones: dict[str, dict],
    eventos: list[dict],
    *,
    incluir_todas: bool = False,
) -> list[dict]:
    """Filas de eventos con orígenes alternativos para Revisión.

    Por defecto solo devuelve las alternativas que tienen más fases que la
    preferida. Con ``incluir_todas=True`` también devuelve las demás para
    enriquecer filas que ya existen por otro indicio; el llamador decide si
    las agrega como filas nuevas.
    """
    filas = []
    for evento in eventos:
        event_id = str(evento.get("event_id") or "")
        item = comparaciones.get(event_id)
        if not item:
            continue
        tiene_mejor = bool(item.get("tiene_alternativa_mejor"))
        if not incluir_todas and not tiene_mejor:
            continue
        if not (item.get("alternativas") or []):
            continue
        preferida = item.get("preferida") or {}
        mejor = item.get("mejor_alternativa") or {}
        texto_motivo = (
            TEXTO_MOTIVO if tiene_mejor else "Soluciones alternativas disponibles"
        )
        filas.append(
            {
                "evento": event_id,
                "id_evento_fuente": str(
                    evento.get("source_event_id") or ""
                ),
                "fila_catalogo": evento.get("raw_index"),
                "fecha_hora": evento.get("event_time") or "",
                "latitud": evento.get("latitude"),
                "longitud": evento.get("longitude"),
                "profundidad_km": evento.get("depth_km"),
                "magnitud": evento.get("magnitude"),
                "tipo_mag": evento.get("magnitude_type") or "",
                "analista": evento.get("analyst") or "",
                "prioridad": item.get("prioridad") or "Informativa",
                "motivo": MOTIVO,
                "motivo_prioridad": TEXTO_MOTIVO if tiene_mejor else texto_motivo,
                "texto_motivo": texto_motivo,
                "fuerza": "",
                "patron": "",
                "contexto": "",
                "n_usadas": preferida.get("used_phase_count", 0),
                "max_residual_usado": "",
                "sospechoso": "No",
                "cruce_eventquery": "",
                "revision_prioritaria": "No",
                "tipos_indicio": "origen_alternativo",
                "resumen": (
                    f"Solución alternativa: "
                    f"{mejor.get('used_phase_count', 0)} fases usadas vs "
                    f"{preferida.get('used_phase_count', 0)} de la preferida"
                ),
                "origen_alternativo": item,
                "delta_fases": item.get("delta_fases", 0),
                "delta_estaciones": item.get("delta_estaciones", 0),
                "n_origenes": item.get("n_origenes", 0),
                "n_alternativas": item.get("n_alternativas", 0),
            }
        )
    return filas


def _modo_normalizado(valor) -> str:
    texto = str(valor or "").strip().lower()
    if texto == "manual":
        return "manual"
    if texto in ("automatic", "automatica", "automática", "auto"):
        return "automatic"
    return "sin_dato"


def _fase_normalizada(valor) -> str:
    texto = str(valor or "").strip().upper()
    if texto in ("P", "S"):
        return texto
    return "OTRA" if texto else ""


def resumen_fases(fases: list[dict]) -> dict:
    """Conteos de fases usadas por modo y por código P/S."""
    resumen = {
        "total": 0,
        "manuales": 0,
        "automaticas": 0,
        "sin_dato": 0,
        "por_fase": {
            "P": {"total": 0, "manuales": 0, "automaticas": 0},
            "S": {"total": 0, "manuales": 0, "automaticas": 0},
            "OTRA": {"total": 0, "manuales": 0, "automaticas": 0},
        },
    }
    for fase in fases:
        resumen["total"] += 1
        modo = _modo_normalizado(fase.get("modo") or fase.get("pick_status"))
        if modo == "manual":
            resumen["manuales"] += 1
        elif modo == "automatic":
            resumen["automaticas"] += 1
        else:
            resumen["sin_dato"] += 1
        grupo = fase.get("fase") or "OTRA"
        if grupo not in resumen["por_fase"]:
            grupo = "OTRA"
        detalle = resumen["por_fase"][grupo]
        detalle["total"] += 1
        if modo == "manual":
            detalle["manuales"] += 1
        elif modo == "automatic":
            detalle["automaticas"] += 1
    return resumen


def _enriquecer_origen(
    origen: dict | None, fases: list[dict], perfil=None
) -> dict | None:
    if origen is None:
        return None
    copia = dict(origen)
    copia["fases"] = [dict(fase) for fase in fases]
    copia["resumen_fases"] = resumen_fases(copia["fases"])
    lat = _flotante(origen.get("latitude"))
    lon = _flotante(origen.get("longitude"))
    if perfil is not None and lat is not None and lon is not None:
        try:
            from . import plots

            proyeccion = plots.proyectar_en_perfil(lon, lat, perfil)
            if proyeccion:
                perp, along = proyeccion
                copia["perfil_id"] = str(perfil.get("id") or "")
                copia["perp_km"] = round(float(perp), 3)
                copia["along_km"] = round(float(along), 3)
        except Exception:
            pass
    return copia


def detalle_fases_origenes(
    workspace: Path, source_id: str, event_id: str
) -> dict | None:
    """Preferida y alternativas de un evento con sus fases P/S por estación.

    Se lee solo el evento pedido: es el endpoint que usa el modal y no debe
    recorrer todo ``origenes.jsonl`` ni cargar fases de otros eventos.
    """
    event_id = str(event_id or "")
    if not event_id:
        return None
    origenes = canonical.leer_origenes_eventos(
        workspace, source_id, [event_id]
    )
    if not origenes:
        return None
    comparacion = comparar(origenes).get(event_id)
    if not comparacion:
        return None
    ruta_fases = canonical.ruta_origenes_fases(workspace, source_id)
    disponible = ruta_fases.is_file()
    filas_fases = (
        canonical.leer_origenes_fases_eventos(
            workspace, source_id, [event_id]
        )
        if disponible
        else []
    )
    por_origen: dict[str, list[dict]] = defaultdict(list)
    for fila in filas_fases:
        if str(fila.get("event_id") or "") != event_id:
            continue
        origin_id = str(fila.get("origin_id") or "")
        if not origin_id:
            continue
        fase = _fase_normalizada(fila.get("phase"))
        por_origen[origin_id].append(
            {
                "network": str(fila.get("network") or ""),
                "station": str(fila.get("station") or ""),
                "location": str(fila.get("location") or ""),
                "channel": str(fila.get("channel") or ""),
                "fase": fase,
                "modo": _modo_normalizado(fila.get("pick_status")),
            }
        )

    perfil = None
    perfil_mapa = None
    try:
        from . import panels, plots

        pref = comparacion.get("preferida") or {}
        perfil = plots.perfil_para_evento(
            pref.get("latitude"),
            pref.get("longitude"),
            pref.get("depth_km"),
        )
        if perfil is not None:
            perfil_id = str(perfil.get("id") or "")
            serie = panels.perfiles_grafico([perfil_id]).get(perfil_id)
            if serie:
                perfil_mapa = {"id": perfil_id, **serie}
    except Exception:
        perfil = None
        perfil_mapa = None

    alternativas = [
        _enriquecer_origen(
            alternativa,
            por_origen.get(str(alternativa.get("origin_id") or ""), []),
            perfil=perfil,
        )
        for alternativa in comparacion.get("alternativas") or []
    ]
    mejor = comparacion.get("mejor_alternativa")
    mejor_enriquecida = _enriquecer_origen(
        mejor,
        por_origen.get(str((mejor or {}).get("origin_id") or ""), []),
        perfil=perfil,
    )
    preferida = _enriquecer_origen(
        comparacion.get("preferida"),
        por_origen.get(
            str((comparacion.get("preferida") or {}).get("origin_id") or ""),
            [],
        ),
        perfil=perfil,
    )
    return {
        "event_id": event_id,
        "disponible": disponible,
        "tiene_alternativa_mejor": bool(
            comparacion.get("tiene_alternativa_mejor")
        ),
        "delta_fases": comparacion.get("delta_fases", 0),
        "delta_estaciones": comparacion.get("delta_estaciones", 0),
        "preferida": preferida,
        "mejor_alternativa": mejor_enriquecida,
        "alternativas": alternativas,
        "tabla_mejor": tabla_fases_estaciones(
            preferida, mejor_enriquecida
        ),
        "perfil_mapa": perfil_mapa,
    }


def _etiqueta_estacion(fase: dict) -> str:
    network = str(fase.get("network") or "").strip()
    station = str(fase.get("station") or "").strip()
    if network and station:
        base = f"{network}.{station}"
    else:
        base = station or network or "—"
    location = str(fase.get("location") or "").strip()
    return f"{base}.{location}" if location else base


def tabla_fases_estaciones(
    preferida: dict | None, alternativa: dict | None
) -> list[dict]:
    """Filas comparativas por estación con las fases P y S de ambos orígenes."""
    filas: dict[str, dict] = {}
    for rol, origen in (("preferida", preferida), ("alternativa", alternativa)):
        for fase in (origen or {}).get("fases") or []:
            codigo = fase.get("fase") or ""
            if codigo not in ("P", "S"):
                continue
            etiqueta = _etiqueta_estacion(fase)
            fila = filas.setdefault(
                etiqueta,
                {
                    "estacion": etiqueta,
                    "preferida": {"P": [], "S": []},
                    "alternativa": {"P": [], "S": []},
                },
            )
            modo = fase.get("modo") or "sin_dato"
            if modo not in fila[rol][codigo]:
                fila[rol][codigo].append(modo)
    return [filas[clave] for clave in sorted(filas)]
