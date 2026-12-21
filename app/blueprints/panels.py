"""Paneles de contexto sismotectónico por perfil."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urlencode
from uuid import uuid4

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required

from ..domain.catalogs import canonical
from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import Job, User, utcnow
from ..security import (
    permiso_requerido,
    puede_ver_trabajo,
    tiene_permiso,
    tiene_rol,
)
from ..services import (
    availability,
    colores,
    indicios,
    panels,
    picks_coverage,
    picks_signal,
    plots,
    preference_changes,
    referencias,
    review,
    review_drafts,
    review_reports,
)
from ..services.audit import registrar
from ..services.borders import texto_frontera_coords
from ..services.history import datos as historico_datos
from ..services.maps import modo_mapa
from ..services.sources import etiqueta_mostrada
from ..services.workspace import ruta_workspace

panels_bp = Blueprint("panels", __name__)

TIPOS_VALIDOS = {"", "no_actualizado", "repetido"}
TIPOS_PLURAL = {
    "no_actualizado": "No actualizados",
    "repetido": "Repetidos",
}


def _url_panel(
    job_id: str,
    dataset: str,
    tipo: str = "",
    fuente: str = "",
    grupo: str = "",
    ident: str = "",
) -> str:
    parametros = {"job_id": job_id, "dataset": dataset}
    if tipo:
        parametros["tipo"] = tipo
    if fuente:
        parametros["fuente"] = fuente
    if grupo:
        parametros["grupo"] = grupo
    if ident:
        parametros["ident"] = ident
    return url_for("panels.index", **parametros)


def _job_panel(job_id: str) -> Job:
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    if not puede_ver_trabajo(job, current_user):
        abort(403)
    return job


def _referencia_vacia(job: Job) -> bool:
    referencia = fuentes_manifest.referencia().id
    return any(
        source.kind == referencia and source.status == "empty"
        for source in job.sources
    )


def _titulo_tipo(tipo: str) -> str:
    return "Todos los tipos" if not tipo else TIPOS_PLURAL.get(tipo, tipo)


def _fuentes_observaciones() -> tuple[str, ...]:
    return tuple(
        definicion.id
        for definicion in fuentes_manifest.locales()
        if definicion.visible_in_observaciones
    )


def _titulo_fuente(fuente: str) -> str:
    return "Todas las fuentes" if not fuente else panels.etiqueta_fuente(fuente)


def _leer_panel(job: Job, dataset: str | None = None) -> dict:
    """Dataset y filtros del panel, validados para las vistas de detalle."""
    workspace = ruta_workspace(job.id)
    opciones = panels.datasets_disponibles(workspace)
    if not opciones:
        abort(404)
    claves = [opcion["clave"] for opcion in opciones]
    dataset = dataset or request.args.get("dataset") or claves[0]
    if dataset not in claves:
        abort(404)
    tipo = request.args.get("tipo", "")
    fuente = request.args.get("fuente", "")
    if dataset == "observaciones":
        if tipo not in TIPOS_VALIDOS:
            tipo = ""
        if fuente not in _fuentes_observaciones():
            fuente = ""
    else:
        tipo = ""
        fuente = ""
    datos = panels.filtrar(
        panels.cargar(workspace, dataset), tipo or None, fuente or None
    )
    titulo = next(
        (opcion["titulo"] for opcion in opciones if opcion["clave"] == dataset),
        dataset,
    )
    return {
        "workspace": workspace,
        "opciones": opciones,
        "dataset": dataset,
        "dataset_titulo": titulo,
        "tipo": tipo,
        "fuente": fuente,
        "datos": datos,
    }


def _clave_fecha(valor) -> str:
    return " ".join(str(valor or "").split())


def _entero(valor, defecto: int = 0) -> int:
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return defecto


def _analista_evento(evento: dict) -> str:
    return str(
        evento.get("analista") or evento.get("analista_canonico") or ""
    ).strip()


def _coincide_analista(evento: dict, analista: str) -> bool:
    if not analista:
        return True
    nombre = _analista_evento(evento)
    if analista == "__sin__":
        return not nombre
    return nombre == analista


def _filtrar_eventos_panel(
    eventos: list[dict],
    *,
    cruce: bool = False,
    sospechosos: bool = False,
    analista: str = "",
) -> list[dict]:
    """Aplica los filtros de estado que comparten índice y grupo."""
    return [
        evento
        for evento in eventos
        if (not cruce or evento.get("cruce_eventquery") == "con_cruce")
        and (not sospechosos or evento.get("sospechoso"))
        and _coincide_analista(evento, analista)
    ]


def _filtros_panel_actuales() -> dict[str, str]:
    filtros = {}
    for clave in ("analista", "cruce", "sospechosos"):
        valor = request.args.get(clave, "").strip()
        if valor:
            filtros[clave] = valor
    return filtros


def _url_con_filtros(url: str, filtros: dict[str, str] | None = None) -> str:
    limpios = {
        clave: valor
        for clave, valor in (filtros or {}).items()
        if valor
    }
    if not limpios:
        return url
    separador = "&" if "?" in url else "?"
    return f"{url}{separador}{urlencode(limpios)}"


def _distancias_picks(detalle) -> dict[str, float]:
    """Distancia por estación a partir del detalle de cobertura."""
    if isinstance(detalle, str):
        try:
            detalle = json.loads(detalle)
        except (TypeError, ValueError):
            return {}
    if not isinstance(detalle, list):
        return {}
    distancias = {}
    for item in detalle:
        if not isinstance(item, dict):
            continue
        red = str(item.get("network") or "").strip()
        estacion = str(item.get("station") or "").strip()
        etiqueta = f"{red}.{estacion}" if red else estacion
        distancia = item.get("distance_km")
        if not etiqueta or distancia is None:
            continue
        try:
            valor = float(distancia)
        except (TypeError, ValueError):
            continue
        distancias[etiqueta] = round(valor, 1)
    return distancias


def _datos_picks(calidad: dict, pick: dict) -> dict:
    """Campos de cobertura, señal y calidad de un evento."""
    calidad = calidad or {}
    pick = pick or {}
    n_usadas = calidad.get("n_usadas")
    if n_usadas in (None, ""):
        n_usadas = pick.get("n_usadas")
    picks_total = _entero(pick.get("total_n")) or _entero(
        calidad.get("picks_total")
    )
    picks_sin_picar = (
        _entero(pick.get("sin_picar_n"))
        if pick
        else _entero(calidad.get("picks_sin_picar"))
    )
    picks_no_usadas = (
        _entero(pick.get("no_usadas_n"))
        if pick
        else _entero(calidad.get("picks_no_usadas"))
    )
    senal_estado = str(
        pick.get("senal_estado")
        or calidad.get("picks_senal_estado")
        or ""
    )
    if not senal_estado and picks_total:
        senal_estado = "pendiente"
    senal_n = (
        _entero(pick.get("senal_n"))
        if pick
        else _entero(calidad.get("picks_senal_n"))
    )
    return {
        "n_disponibles": calidad.get("n_disponibles"),
        "n_usadas": n_usadas,
        "inventario_disponible": calidad.get("inventario_disponible"),
        "azimutal_gap": calidad.get("azimutal_gap", ""),
        "max_residual_usado": calidad.get("max_residual_usado", ""),
        "residual_mediana": calidad.get("residual_mediana", ""),
        "patron": calidad.get("patron", ""),
        "extremo": calidad.get("extremo", ""),
        "contexto": calidad.get("contexto", ""),
        "wadati_n": calidad.get("wadati_n", ""),
        "wadati_vp_vs": calidad.get("wadati_vp_vs", ""),
        "wadati_r2": calidad.get("wadati_r2", ""),
        "wadati_dispersion": calidad.get("wadati_dispersion", ""),
        "wadati_calidad": calidad.get("wadati_calidad", ""),
        "prioridad": calidad.get("prioridad", ""),
        "cruce_eventquery": calidad.get("cruce_eventquery", ""),
        "fuerza": calidad.get("fuerza", ""),
        "picks_total": picks_total,
        "picks_sin_picar": picks_sin_picar,
        "picks_no_usadas": picks_no_usadas,
        "picks_fases_no_usadas": _entero(
            pick.get("fases_no_usadas_n")
        ),
        "picks_min_distancia": pick.get("min_distancia_km") or "",
        "picks_estaciones": pick.get("estaciones") or "",
        "picks_prioridad": pick.get("prioridad") or "",
        "picks_distancias": (
            _distancias_picks(pick.get("detalle")) if senal_n else {}
        ),
        "picks_senal_n": senal_n,
        "picks_senal_estaciones": pick.get("senal_estaciones") or "",
        "picks_senal_detalle": {},
        "picks_senal_debiles_n": 0,
        "picks_senal_solo_p_n": 0,
        "picks_senal_solo_s_n": 0,
        "picks_senal_estado": senal_estado,
        "picks_senal_actualizado": pick.get("senal_actualizado") or "",
        "senal_pendiente": bool(
            picks_total and senal_estado == "pendiente"
        ),
    }


def _aplicar_senal(
    datos: dict,
    resultado,
    distancias: dict | None = None,
) -> dict:
    """Completa un evento con el detalle vigente de la base de señal."""
    combinadas = dict(distancias or {})
    combinadas.update(datos.get("picks_distancias") or {})
    detalle: dict = {}
    if resultado is not None:
        detalle = picks_signal.detalle_ui(
            getattr(resultado, "detalle", None)
        )
        datos["picks_senal_n"] = int(
            getattr(resultado, "senal_n", 0) or 0
        )
        datos["picks_senal_estaciones"] = (
            getattr(resultado, "senal_estaciones", "") or ""
        )
        datos["picks_senal_estado"] = (
            getattr(resultado, "estado", "") or "pendiente"
        )
        datos["picks_senal_debiles_n"] = len(
            detalle.get("debiles") or {}
        )
        datos["picks_senal_solo_p_n"] = len(
            detalle.get("solo_p") or {}
        )
        datos["picks_senal_solo_s_n"] = len(
            detalle.get("solo_s") or {}
        )
        datos["senal_pendiente"] = bool(
            datos.get("picks_total")
            and datos["picks_senal_estado"] == "pendiente"
        )
        analizado = getattr(resultado, "analizado_en", None)
        if analizado is not None:
            datos["picks_senal_actualizado"] = analizado.isoformat()
    combinadas.update(detalle.get("distancias") or {})
    datos["picks_distancias"] = combinadas
    detalle["distancias"] = combinadas
    datos["picks_senal_detalle"] = detalle
    return datos


def _antecedentes_panel(workspace, eventos: list[dict]):
    """Calidad, prioridad, cruce y cobertura de picks por evento."""
    fuentes = {
        evento.get("fuente")
        for evento in eventos
        if evento.get("fuente") and not evento.get("es_referencia")
    }
    for ruta in (Path(workspace) / "datos").glob("atribucion_*.csv"):
        fuente = ruta.stem.removeprefix("atribucion_")
        definicion = fuentes_manifest.por_id(fuente)
        if definicion is not None and definicion.es_local and not definicion.derived:
            fuentes.add(fuente)
    por_fecha: dict[tuple[str, str], dict] = {}
    calidad_por_evento: dict[str, dict] = {}
    calidad_por_fila: dict[tuple[str, str], dict] = {}
    sin_calidad: set[str] = set()
    for fuente in fuentes:
        filas = indicios.leer_calidad(workspace, fuente)
        if not filas:
            sin_calidad.add(fuente)
            filas = indicios.leer_indicios(workspace, fuente)
        for fila in filas:
            clave = (fuente, _clave_fecha(fila.get("fecha_hora")))
            por_fecha[clave] = fila
            evento_id = str(fila.get("evento") or "").strip()
            if evento_id:
                calidad_por_evento[evento_id] = fila
            fila_catalogo = str(fila.get("fila_catalogo") or "").strip()
            if fila_catalogo:
                calidad_por_fila[(fuente, fila_catalogo)] = fila
    por_referencia: dict[str, dict] = {}
    try:
        datos = indicios.leer_detalle_cruce(workspace)
    except Exception:
        datos = {}
    for grupo in (datos.get("sin_cruce") or {}).get("eventos") or []:
        por_referencia[str(grupo.get("fila"))] = grupo
    canonicos = {
        fuente: canonical.leer_canonico(workspace, fuente)
        for fuente in fuentes
    }
    soluciones_referencia = referencias.soluciones_por_referencia(
        workspace, canonicos
    )
    picks_por_evento: dict[str, dict] = {}
    picks_por_fila: dict[tuple[str, str], dict] = {}
    senal_por_evento: dict[str, object] = {}
    distancias_por_evento: dict[str, dict[str, float]] = {}
    for fuente in fuentes:
        filas = picks_coverage.leer_crudo(workspace, fuente)
        terminales = []
        huellas = {}
        analizados = set()
        for fila in filas:
            event_id = str(fila.get("evento") or "").strip()
            if not event_id:
                continue
            estado_senal = str(fila.get("senal_estado") or "")
            if estado_senal in picks_signal.ESTADOS_TERMINALES:
                decodificada = picks_coverage.decodificar_fila(fila)
                huella = picks_signal.huella_fila(decodificada)
                huellas[event_id] = huella
                terminales.append((event_id, huella))
                if estado_senal == "analizado":
                    analizados.add(event_id)
        try:
            resultados = picks_signal.mapa_resultados_por_claves(
                fuente, terminales
            )
        except Exception:  # noqa: BLE001 - la señal es opcional
            resultados = {}
        if analizados:
            try:
                distancias_por_evento.update(
                    picks_signal.distancias_canonicas(
                        workspace, fuente, event_ids=analizados
                    )
                )
            except Exception:  # noqa: BLE001 - la distancia es opcional
                pass
        for fila in filas:
            evento_id = str(fila.get("evento") or "").strip()
            if evento_id:
                picks_por_evento[evento_id] = fila
                resultado = resultados.get(
                    (evento_id, huellas.get(evento_id))
                )
                if resultado is not None:
                    senal_por_evento[evento_id] = resultado
            fila_catalogo = str(fila.get("fila_catalogo") or "").strip()
            if fila_catalogo:
                picks_por_fila[(fuente, fila_catalogo)] = fila
    return (
        por_fecha,
        por_referencia,
        canonicos,
        picks_por_evento,
        picks_por_fila,
        calidad_por_evento,
        calidad_por_fila,
        sin_calidad,
        soluciones_referencia,
        senal_por_evento,
        distancias_por_evento,
    )


def _buscar_canonico(eventos, fecha, lat, lon):
    clave = _clave_fecha(fecha)
    if not clave:
        return None
    candidatos = [
        evento
        for evento in eventos
        if _clave_fecha(evento.get("event_time")) == clave
    ]
    if not candidatos:
        return None

    def distancia(evento):
        try:
            otra_lat = float(evento.get("latitude"))
            otra_lon = float(evento.get("longitude"))
        except (TypeError, ValueError):
            return 0.0
        if lat is None or lon is None:
            return 0.0
        return abs(otra_lat - lat) + abs(otra_lon - lon)

    return min(candidatos, key=distancia)


def _volver_panel_evento(
    job: Job,
    dataset: str,
    tipo: str,
    fuente: str,
    evento: dict,
    defecto: str,
) -> str:
    """Vuelve a Paneles con el perfil, territorio y filtros del evento."""
    filtros = _filtros_panel_actuales()
    if evento.get("perfil"):
        grupo, ident = "perfil", str(evento["perfil"])
    elif evento.get("territorio"):
        grupo, ident = "territorio", str(evento["territorio"])
    else:
        return _url_con_filtros(defecto, filtros)
    return _url_con_filtros(
        _url_panel(
            job.id,
            dataset,
            tipo=tipo,
            fuente=fuente,
            grupo=grupo,
            ident=ident,
        ),
        filtros,
    )


def _eventos_vista(
    job: Job,
    eventos: list[dict],
    volver: str,
    antecedentes=None,
    volver_etiqueta: str = "Volver al listado",
    volver_por_evento: Callable[[dict], str] | None = None,
) -> list[dict]:
    (
        por_fecha,
        por_referencia,
        canonicos,
        picks_por_evento,
        picks_por_fila,
        calidad_por_evento,
        calidad_por_fila,
        _sin_calidad,
        soluciones_referencia,
        senal_por_evento,
        distancias_por_evento,
    ) = antecedentes or ({}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {})
    puede_solicitar = tiene_permiso(current_user, "revisiones.crear")
    workspace_panel = ruta_workspace(job.id)
    indice_preferencias = indicios.indice_preferencias_cruce(workspace_panel)
    atribuciones_referencias = indicios.atribucion_referencias(workspace_panel)
    cambios_referencia = {}
    if any(evento.get("es_referencia") for evento in eventos):
        cambios_referencia = preference_changes.cambios_de_trabajo(
            job, current_user
        ).get("por_referencia") or {}
    vista = []
    for evento in eventos:
        origen = evento.get("origen") or {}
        tabla = origen.get("tabla")
        fila = origen.get("fila")
        indicio = None
        sin_cruce = None
        canonico = None
        atribucion_publicacion = None
        cambio_preferencia = None
        if evento.get("es_referencia"):
            atribucion_publicacion = atribuciones_referencias.get(str(fila))
            cambio_preferencia = cambios_referencia.get(str(fila))
            sin_cruce = por_referencia.get(str(fila))
        else:
            indicio = por_fecha.get(
                (evento.get("fuente"), _clave_fecha(evento.get("fecha")))
            )
            eventos_fuente = canonicos.get(evento.get("fuente")) or []
            if tabla == "catalogos" and isinstance(fila, int):
                if 0 <= fila < len(eventos_fuente):
                    canonico = eventos_fuente[fila]
            else:
                canonico = _buscar_canonico(
                    eventos_fuente,
                    evento.get("fecha"),
                    evento.get("lat"),
                    evento.get("lon"),
                )
        evento_id = str(
            (canonico or {}).get("event_id")
            or evento.get("id")
            or ""
        )
        soluciones_senal: list[dict] = []
        senal_evento_id = ""
        senal_fuente = ""
        if evento.get("es_referencia"):
            pref_keys = {
                (str(sol.get("fuente") or ""), str(sol.get("evento_local") or ""))
                for sol in (atribucion_publicacion or {}).get("preferentes") or []
            }
            for solucion in soluciones_referencia.get(str(fila)) or []:
                local_id = str(solucion.get("evento_local") or "")
                local_fuente = str(solucion.get("fuente") or "")
                if not local_id or not local_fuente:
                    continue
                local_fila = str(solucion.get("fila_local") or "")
                pick_local = picks_por_evento.get(local_id) or (
                    picks_por_fila.get((local_fuente, local_fila))
                ) or {}
                calidad_local = calidad_por_evento.get(local_id) or (
                    calidad_por_fila.get((local_fuente, local_fila))
                ) or {}
                soluciones_senal.append(
                    {
                        **solucion,
                        **_aplicar_senal(
                            _datos_picks(calidad_local, pick_local),
                            senal_por_evento.get(local_id),
                            distancias_por_evento.get(local_id),
                        ),
                        "senal_evento_id": local_id,
                        "senal_fuente": local_fuente,
                        "es_preferente": (
                            local_fuente,
                            local_id,
                        ) in pref_keys,
                    }
                )
            soluciones_senal.sort(
                key=lambda sol: not bool(sol.get("es_preferente"))
            )
            datos = (
                soluciones_senal[0]
                if soluciones_senal
                else _datos_picks({}, {})
            )
        else:
            pick = picks_por_evento.get(evento_id)
            if pick is None:
                pick = picks_por_fila.get(
                    (evento.get("fuente"), str(fila or ""))
                )
            pick = pick or {}
            calidad = (
                calidad_por_evento.get(evento_id)
                or calidad_por_fila.get(
                    (evento.get("fuente"), str(fila or ""))
                )
                or indicio
                or {}
            )
            datos = _aplicar_senal(
                _datos_picks(calidad, pick),
                senal_por_evento.get(evento_id),
                distancias_por_evento.get(evento_id),
            )
            senal_evento_id = evento_id
            senal_fuente = str(evento.get("fuente") or "")
            preferencia_cruce = None
            if (
                str(datos.get("cruce_eventquery") or "") == "con_cruce"
                and canonico
            ):
                preferencia_cruce = indicios.preferencia_cruce_eventquery(
                    workspace_panel,
                    senal_fuente,
                    canonico,
                    indice=indice_preferencias,
                )
                if preferencia_cruce is not None:
                    datos["cruce_preferente"] = preferencia_cruce["preferente"]
                    datos["cruce_no_preferente"] = not preferencia_cruce[
                        "preferente"
                    ]
                    datos["cruce_preferencia"] = preferencia_cruce
                    if not preferencia_cruce["preferente"]:
                        datos["prioridad"] = indicios.prioridad_evento(
                            False,
                            datos.get("fuerza") or "",
                            bool(evento.get("sospechoso")),
                        )
        url = None
        revision_url = None
        if tabla and fila is not None:
            destino = volver_por_evento(evento) if volver_por_evento else volver
            separador = "&" if "?" in destino else "?"
            volver_evento = (
                f"{destino}{separador}sel={quote(str(evento.get('id') or ''))}"
            )
            url = url_for(
                "results.detalle",
                job_id=job.id,
                tabla=tabla,
                opcion=origen.get("opcion"),
                fila=fila,
                volver=volver_evento,
                volver_etiqueta=volver_etiqueta,
            )
            if puede_solicitar:
                revision_url = url_for(
                    "results.revisar_evento",
                    job_id=job.id,
                    tabla=tabla,
                    opcion=origen.get("opcion"),
                    fila=fila,
                    volver=volver_evento,
                    volver_etiqueta=volver_etiqueta,
                )
        vista.append(
            {
                "id": evento["id"],
                "fecha": evento["fecha"],
                "lat": evento["lat"],
                "lon": evento["lon"],
                "perfil": evento["perfil"],
                "analista": evento.get("analista", ""),
                "along_km": evento["along_km"],
                "tipo_observacion": evento["tipo_observacion"],
                "fuente": evento["fuente"],
                "fuente_etiqueta": evento.get("fuente_etiqueta", ""),
                "es_referencia": bool(evento.get("es_referencia")),
                "percibido": evento.get("percibido", ""),
                "color": evento.get("color", ""),
                "mag": evento["mag"],
                "tipo": evento.get("tipo", ""),
                "prof": evento["prof"],
                "mina": evento.get("mina"),
                "revision": evento["revision"],
                "sospechoso": evento["sospechoso"],
                "territorio": evento["territorio"],
                "url": url,
                "revision_url": revision_url,
                "fila_catalogo": fila,
                "evento": evento.get("evento") or evento_id,
                "id_evento_fuente": (
                    evento.get("id_evento_fuente")
                    or str((canonico or {}).get("source_event_id") or "")
                ),
                "evento_id": evento_id,
                "senal_evento_id": senal_evento_id,
                "senal_fuente": senal_fuente,
                "soluciones_senal": soluciones_senal,
                "atribucion_publicacion": atribucion_publicacion,
                "cambio_preferencia": cambio_preferencia,
                "analista_canonico": (canonico or {}).get("analyst", ""),
                "prioridad": datos.get("prioridad", ""),
                "cruce_eventquery": datos.get("cruce_eventquery", ""),
                "cruce_preferente": datos.get("cruce_preferente"),
                "cruce_no_preferente": bool(
                    datos.get("cruce_no_preferente")
                ),
                "cruce_preferencia": datos.get("cruce_preferencia"),
                "cruce_aplica": not bool(evento.get("es_referencia")),
                "solucion": (
                    "Sospechosa" if evento.get("sospechoso") else "Normal"
                ),
                "fuerza": datos.get("fuerza", ""),
                "n_disponibles": datos.get("n_disponibles"),
                "n_usadas": datos.get("n_usadas"),
                "inventario_disponible": datos.get("inventario_disponible"),
                "azimutal_gap": datos.get("azimutal_gap", ""),
                "max_residual_usado": datos.get("max_residual_usado", ""),
                "residual_mediana": datos.get("residual_mediana", ""),
                "patron": datos.get("patron", ""),
                "extremo": datos.get("extremo", ""),
                "contexto": datos.get("contexto", ""),
                "wadati_n": datos.get("wadati_n", ""),
                "wadati_vp_vs": datos.get("wadati_vp_vs", ""),
                "wadati_r2": datos.get("wadati_r2", ""),
                "wadati_dispersion": datos.get("wadati_dispersion", ""),
                "wadati_calidad": datos.get("wadati_calidad", ""),
                "picks_total": datos.get("picks_total", 0),
                "picks_sin_picar": datos.get("picks_sin_picar", 0),
                "picks_no_usadas": datos.get("picks_no_usadas", 0),
                "picks_fases_no_usadas": datos.get(
                    "picks_fases_no_usadas", 0
                ),
                "picks_min_distancia": datos.get(
                    "picks_min_distancia", ""
                ),
                "picks_estaciones": datos.get("picks_estaciones", ""),
                "picks_prioridad": datos.get("picks_prioridad", ""),
                "picks_distancias": datos.get("picks_distancias", {}),
                "picks_senal_n": datos.get("picks_senal_n", 0),
                "picks_senal_estaciones": datos.get(
                    "picks_senal_estaciones", ""
                ),
                "picks_senal_detalle": datos.get(
                    "picks_senal_detalle", {}
                ),
                "picks_senal_debiles_n": datos.get(
                    "picks_senal_debiles_n", 0
                ),
                "picks_senal_solo_p_n": datos.get(
                    "picks_senal_solo_p_n", 0
                ),
                "picks_senal_solo_s_n": datos.get(
                    "picks_senal_solo_s_n", 0
                ),
                "picks_senal_estado": datos.get(
                    "picks_senal_estado", ""
                ),
                "picks_senal_actualizado": datos.get(
                    "picks_senal_actualizado", ""
                ),
                "senal_pendiente": (
                    any(
                        solucion.get("senal_pendiente")
                        for solucion in soluciones_senal
                    )
                    if soluciones_senal
                    else bool(datos.get("senal_pendiente"))
                ),
                "sin_cruce": bool(sin_cruce),
                "candidato_local": (sin_cruce or {}).get("candidato"),
                "posible_relacion_sin_cruce": None,
            }
        )
    if any(
        not evento.get("es_referencia")
        and evento.get("cruce_eventquery") == "sin_cruce"
        for evento in vista
    ):
        relaciones = indicios.relaciones_sin_cruce_por_evento(workspace_panel)
        for evento in vista:
            if (
                evento.get("es_referencia")
                or evento.get("cruce_eventquery") != "sin_cruce"
            ):
                continue
            clave = (
                str(evento.get("fuente") or ""),
                str(evento.get("evento_id") or evento.get("evento") or ""),
            )
            evento["posible_relacion_sin_cruce"] = relaciones.get(clave)
    return vista


def _adjuntar_revisiones(job: Job, eventos: list[dict]) -> None:
    """Agrega el estado de revisión a cada evento visible."""
    if not eventos:
        return
    if not tiene_permiso(current_user, "revisiones.ver"):
        for evento in eventos:
            evento["revision_info"] = None
            evento["revision_solicitudes"] = []
        return
    fuentes = sorted(
        {
            str(evento.get("fuente") or "")
            for evento in eventos
            if evento.get("fuente")
        }
    )
    estados = review.estados_eventos(
        job.id, fuentes, current_user.id, incluir_otros_trabajos=True
    )
    solicitudes_evento, solicitudes_fila = review.solicitudes_eventos(
        job.id, fuentes, incluir_otros_trabajos=True
    )
    por_fila = {
        (info.get("fila_catalogo"), fuente): info
        for (fuente, _evento), info in estados.items()
        if info.get("fila_catalogo") is not None
    }
    for evento in eventos:
        fuente = str(evento.get("fuente") or "")
        info = estados.get(
            (fuente, str(evento.get("evento_id") or ""))
        )
        if info is None:
            info = por_fila.get((evento.get("fila_catalogo"), fuente))
        evento["revision_info"] = info
        lista = solicitudes_evento.get(
            (fuente, str(evento.get("evento_id") or ""))
        )
        if lista is None:
            lista = solicitudes_fila.get(
                (fuente, evento.get("fila_catalogo"))
            )
        evento["revision_solicitudes"] = lista or []


def _adjuntar_solicitudes_grupos(
    resumen: dict, eventos: list[dict]
) -> None:
    """Agrega el conteo de solicitudes por estado a cada grupo."""
    por_perfil: dict[str, list[dict]] = {}
    por_territorio: dict[str, list[dict]] = {}
    for evento in eventos:
        if evento.get("perfil"):
            por_perfil.setdefault(evento["perfil"], []).append(evento)
        elif evento.get("territorio"):
            por_territorio.setdefault(evento["territorio"], []).append(evento)
    for perfil in resumen.get("perfiles") or []:
        perfil["solicitudes"] = review.contar_solicitudes_por_estado(
            por_perfil.get(perfil.get("id"), [])
        )
    for territorio in resumen.get("territorios") or []:
        territorio["solicitudes"] = review.contar_solicitudes_por_estado(
            por_territorio.get(territorio.get("nombre"), [])
        )


def _solicitudes_iniciales(
    datos_vista: dict, grupo_inicial: str, ident_inicial: str
) -> dict:
    """Conteo del grupo que Paneles selecciona al abrir la vista."""
    elegido = None
    if grupo_inicial == "perfil":
        elegido = next(
            (
                perfil
                for perfil in datos_vista.get("perfiles") or []
                if perfil.get("id") == ident_inicial
            ),
            None,
        )
    elif grupo_inicial == "territorio":
        elegido = next(
            (
                territorio
                for territorio in datos_vista.get("territorios") or []
                if territorio.get("nombre") == ident_inicial
            ),
            None,
        )
    if elegido is None:
        perfiles = datos_vista.get("perfiles") or []
        territorios = datos_vista.get("territorios") or []
        if perfiles:
            elegido = perfiles[0]
        elif territorios:
            elegido = territorios[0]
    return (elegido or {}).get("solicitudes") or {}


def _evento_core(evento: dict) -> dict:
    return {
        "latitud": evento["lat"],
        "longitud": evento["lon"],
        "prof": evento["prof"],
        "magnitud": evento.get("mag", ""),
        "fecha hora": evento.get("fecha", ""),
        "analista": evento.get("analista", ""),
        "percibido": evento.get("percibido", ""),
        "sospechoso": bool(evento.get("sospechoso")),
        "perfil": evento.get("perfil"),
    }


def _fuente_png(ctx: dict) -> str:
    if ctx["dataset"].startswith("catalogo_"):
        return ctx["dataset"].removeprefix("catalogo_")
    # Fuente mixta: se identifica como observaciones para no atribuir el grupo
    # completo a una sola fuente en el título del core.
    return "observaciones"


def _fuente_titulo_png(ctx: dict) -> str:
    if ctx["dataset"].startswith("catalogo_"):
        clave = ctx["dataset"].removeprefix("catalogo_")
        return panels.etiqueta_fuente(clave)
    return _titulo_fuente(ctx["fuente"])


def _parametros_grupo(
    job: Job, ctx: dict, grupo: str, ident: str
) -> dict:
    parametros = {
        "job_id": job.id,
        "dataset": ctx["dataset"],
        "grupo": grupo,
        "ident": ident,
    }
    if ctx["tipo"]:
        parametros["tipo"] = ctx["tipo"]
    if ctx["fuente"]:
        parametros["fuente"] = ctx["fuente"]
    parametros.update(_filtros_panel_actuales())
    return parametros


def _frontera_punto(evento: dict) -> str:
    try:
        return texto_frontera_coords(
            float(evento["lat"]), float(evento["lon"])
        )
    except (KeyError, TypeError, ValueError):
        return "—"


def _puntos_grupo(eventos: list[dict]) -> list[dict]:
    """Puntos del grupo con el mismo contrato que el mapa de Resultados."""
    puntos = []
    for evento in eventos:
        codigo = evento.get("fuente") or "publicado"
        estilo = colores.estilo_punto(
            codigo,
            {
                "percibido": evento.get("percibido", ""),
                "sospechoso": bool(evento.get("sospechoso")),
            },
        )
        puntos.append(
            {
                "fuente": codigo,
                "etiqueta": (
                    "Publicado"
                    if codigo == "publicado"
                    else panels.etiqueta_fuente(codigo)
                ),
                "color": estilo["color"],
                "borde": estilo["borde"],
                "borde_ancho": estilo["borde_ancho"],
                "rol": None,
                "percibido": evento.get("percibido", ""),
                "fecha": evento.get("fecha", ""),
                "lat": evento.get("lat"),
                "lon": evento.get("lon"),
                "prof": evento.get("prof"),
                "along_km": evento.get("along_km"),
                "mina": evento.get("mina"),
                "mag": evento.get("mag", ""),
                "tipo": evento.get("tipo", ""),
                "analista": evento.get("analista", ""),
                "frontera": _frontera_punto(evento),
                "sospechoso": bool(evento.get("sospechoso")),
                "estado": "",
                "url": evento.get("url"),
                "clave": str(evento.get("id") or ""),
            }
        )
    return puntos


def _perfil_grupo(ident: str, puntos: list[dict]) -> dict | None:
    grafico = panels.perfiles_grafico([ident]).get(ident)
    if not grafico:
        return None
    return {
        "id": ident,
        "topo_p": grafico.get("topo_p", []),
        "topo_alt": grafico.get("topo_alt", []),
        "slab_p": grafico.get("slab_p", []),
        "slab_depth": grafico.get("slab_depth", []),
        "slab_lon": grafico.get("slab_lon", []),
        "slab_lat": grafico.get("slab_lat", []),
        "eventos": [
            punto
            for punto in puntos
            if punto.get("along_km") is not None
            and punto.get("prof") is not None
        ],
    }


def _leyenda_grupo(puntos: list[dict]) -> list[dict]:
    items = [
        {
            "etiqueta": "Sismo no percibido / registrado",
            "relleno": colores.COLOR_NO_PERCIBIDO,
            "borde": "#000000",
            "borde_ancho": 1.2,
        },
        {
            "etiqueta": "Sismo percibido",
            "relleno": colores.COLOR_PERCIBIDO,
            "borde": "#000000",
            "borde_ancho": 1.2,
        },
    ]
    if any(punto.get("sospechoso") for punto in puntos):
        items.append(
            {
                "etiqueta": "Sospechoso (borde violeta)",
                "relleno": colores.COLOR_NEUTRO,
                "borde": colores.COLOR_BORDE_SOSPECHOSO,
                "borde_ancho": colores.GROSOR_BORDE_SOSPECHOSO,
            }
        )
    items.append(
        {
            "etiqueta": "Evento seleccionado",
            "relleno": "transparent",
            "borde": colores.COLOR_RESALTADO,
            "borde_ancho": 2.0,
        }
    )
    return items


def _volver_panel(job: Job, valores) -> str:
    volver = str(valores.get("volver") or "").strip()
    if volver.startswith("/") and not volver.startswith("//"):
        return volver
    dataset = str(valores.get("dataset") or "").strip()
    grupo = str(valores.get("grupo") or "").strip()
    ident = str(valores.get("ident") or "").strip()
    if dataset and grupo in ("perfil", "territorio") and ident:
        return url_for(
            "panels.grupo",
            job_id=job.id,
            dataset=dataset,
            grupo=grupo,
            ident=ident,
        )
    return url_for("panels.index", job_id=job.id)


def _volver_etiqueta(valores, defecto: str = "Volver al listado") -> str:
    etiqueta = str(valores.get("volver_etiqueta") or "").strip()
    return (etiqueta or defecto)[:80]


def _usuario_por_codigo(codigo: str, analistas: list[User]) -> User | None:
    texto = str(codigo or "").strip().lower()
    if not texto:
        return None
    for usuario in analistas:
        if str(usuario.analyst_code or "").strip().lower() == texto:
            return usuario
    return None


def _candidato_atribucion(
    workspace, fila: int, ref: dict
) -> tuple[dict | None, dict | None]:
    """Candidato local desde la atribución, aunque no esté en ``sin_cruce``."""
    candidatos = referencias.soluciones_locales(
        workspace,
        fila,
        (ref.get("raw") or {}).get("Analista probable", ""),
    )
    if not candidatos:
        return None, None
    item = candidatos[0]
    fuente = str(item.get("fuente") or "")
    evento = None
    if fuente:
        evento = next(
            (
                candidato
                for candidato in canonical.leer_canonico(workspace, fuente)
                if candidato.get("event_id")
                == item.get("evento_local")
            ),
            None,
        )
    raw = (evento or {}).get("raw") or {}
    candidato = {
        "fuente": fuente,
        "etiqueta": (
            item.get("fuente_etiqueta")
            or fuentes_manifest.etiqueta(fuente)
        ),
        "evento_local": item.get("evento_local") or "",
        "fila_local": item.get("fila_local"),
        "fecha_local": (
            (evento or {}).get("event_time")
            or item.get("event_time")
            or item.get("fecha_local")
            or ""
        ),
        "lat": (
            (evento or {}).get("latitude")
            if evento
            else item.get("lat_local")
        ),
        "lon": (
            (evento or {}).get("longitude")
            if evento
            else item.get("lon_local")
        ),
        "profundidad": (
            (evento or {}).get("depth_km")
            if evento
            else item.get("prof_local")
        ),
        "magnitud": (
            (evento or {}).get("magnitude")
            if evento
            else item.get("mag_local")
        ),
        "tipo_mag": (
            (evento or {}).get("magnitude_type")
            or item.get("tipo_mag_local")
            or ""
        ),
        "analista": (
            item.get("analista")
            or (evento or {}).get("analyst")
            or ""
        ),
        "region": raw.get("Referencia", ""),
        "dt_seg": item.get("dt_seg"),
        "dist_km": item.get("dist_km"),
        "clasificacion": "cercano",
        "motivo_clasificacion": (
            "Candidato local según la atribución de Eventquery."
        ),
        "nota_magnitud": "",
    }
    diferencias = {}
    for clave, propio, otro in (
        ("profundidad", ref.get("depth_km"), candidato["profundidad"]),
        ("magnitud", ref.get("magnitude"), candidato["magnitud"]),
    ):
        if propio is None or otro is None:
            continue
        try:
            diferencias[clave] = round(float(otro) - float(propio), 3)
        except (TypeError, ValueError):
            continue
    grupo = {
        "candidato": candidato,
        "diferencias": diferencias,
        "criterio": {
            "texto": (
                "Candidato local según la atribución de Eventquery. "
                "Revise si la publicación requiere actualización."
            )
        },
    }
    return candidato, grupo


def _contexto_publicacion(job: Job, fila: int):
    workspace = ruta_workspace(job.id)
    referencia = fuentes_manifest.referencia()
    eventos = canonical.leer_canonico(workspace, referencia.id)
    ref = next(
        (evento for evento in eventos if evento.get("raw_index") == fila),
        None,
    )
    if ref is None:
        return None
    datos = indicios.leer_detalle_cruce(workspace)
    grupo = next(
        (
            item
            for item in (datos.get("sin_cruce") or {}).get("eventos") or []
            if item.get("fila") == fila
        ),
        None,
    )
    grupo_sin_cruce = grupo
    candidato = (grupo_sin_cruce or {}).get("candidato")
    cruce = "sin_cruce" if grupo_sin_cruce is not None else "sin_evaluar"
    candidato_ampliado = False
    if candidato is None:
        candidato, grupo = _candidato_atribucion(workspace, fila, ref)
        if candidato is not None:
            cruce = "con_cruce"
    if candidato is None:
        candidato = (grupo_sin_cruce or {}).get("candidato_ampliado")
        if candidato is not None:
            grupo = grupo_sin_cruce
            cruce = "ampliado"
            candidato_ampliado = True
    responsables = review.usuarios_respondedores()
    sugerido = _usuario_por_codigo(
        (candidato or {}).get("analista", ""), responsables
    )
    cambios_trabajo = preference_changes.cambios_de_trabajo(
        job, current_user
    )
    cambio_preferencia = (cambios_trabajo.get("por_referencia") or {}).get(
        str(fila)
    )
    trabajo_anterior_cambio = cambios_trabajo.get("trabajo_anterior")
    lineas_nota = []
    if candidato_ampliado and candidato is not None:
        lineas_nota.extend(
            [
                (
                    "Posible relación con el evento local "
                    f"{candidato.get('evento_local') or candidato.get('fecha_local')}."
                ),
                (
                    "La solución publicada no coincide con la solución local "
                    "preferida y supera los márgenes automáticos."
                ),
            ]
        )
        atribuido = candidato.get("atribuido_a") or {}
        if atribuido.get("evento"):
            lineas_nota.append(
                f"Ya atribuido a {atribuido['evento']} "
                f"({atribuido.get('fecha') or 'fecha no disponible'})."
            )
    if cambio_preferencia:
        lineas_nota.extend(
            [
                (
                    "Se detectó un cambio de solución preferente respecto al "
                    "trabajo anterior. Verifique en las fuentes locales antes "
                    "de decidir si corresponde actualizar o reemplazar la "
                    "publicación actual."
                ),
                f"Antes: {cambio_preferencia['resumen_anterior']}.",
                f"Ahora: {cambio_preferencia['resumen_actual']}.",
            ]
        )
        if cambio_preferencia.get("hay_mas_fases"):
            lineas_nota.append(
                "Diferencia de fases: "
                f"{cambio_preferencia['texto_fases']} "
                f"(clasificación: {cambio_preferencia['clasificacion_fases']})."
            )
    nota_sugerida = "\n".join(lineas_nota)
    return {
        "referencia": referencia,
        "ref": ref,
        "grupo": grupo,
        "candidato": candidato,
        "candidato_ampliado": candidato_ampliado,
        "cruce": cruce,
        "sugerido": sugerido,
        "responsables": responsables,
        "nota_sugerida": nota_sugerida,
        "cambio_preferencia": cambio_preferencia,
        "trabajo_anterior_cambio": trabajo_anterior_cambio,
        "supervisores_copia": review.supervisores_con_correo(),
    }


@panels_bp.route(
    "/jobs/<job_id>/paneles/publicacion/<int:fila>",
    methods=["GET", "POST"],
)
@login_required
@permiso_requerido("paneles.ver")
def revision_publicacion(job_id: str, fila: int):
    """Solicitud de revisión de un evento publicado en Eventquery."""
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    contexto = _contexto_publicacion(job, fila)
    if contexto is None:
        abort(404)
    ref = contexto["ref"]
    candidato = contexto["candidato"]
    grupo = contexto["grupo"]
    volver = _volver_panel(job, request.values)
    volver_etiqueta = _volver_etiqueta(request.values)

    def _render(estado_http: int = 200):
        return (
            render_template(
                "panels/publicacion.html",
                job=job,
                fila=fila,
                referencia=contexto["referencia"],
                ref=ref,
                grupo=grupo,
                candidato=candidato,
                candidato_ampliado=contexto["candidato_ampliado"],
                sugerido=contexto["sugerido"],
                responsables=contexto["responsables"],
                nota_sugerida=contexto["nota_sugerida"],
                cambio_preferencia=contexto["cambio_preferencia"],
                trabajo_anterior_cambio=contexto["trabajo_anterior_cambio"],
                supervisores_copia=contexto["supervisores_copia"],
                volver=volver,
                volver_etiqueta=volver_etiqueta,
                dataset=request.values.get("dataset", ""),
                grupo_panel=request.values.get("grupo", ""),
                ident=request.values.get("ident", ""),
            ),
            estado_http,
        )

    if request.method != "POST":
        return _render()

    asignado = None
    valor = request.form.get("asignado", "").strip()
    if valor:
        try:
            asignado = db.session.get(User, int(valor))
        except (TypeError, ValueError):
            asignado = None
    if asignado is None and not contexto["candidato_ampliado"]:
        asignado = contexto["sugerido"]
    if asignado is None:
        flash("Seleccione un responsable para la revisión.", "danger")
        return _render(400)
    if not asignado.active or not tiene_permiso(
        asignado, "revisiones.responder"
    ) or not (
        tiene_rol(asignado, "analista") or tiene_rol(asignado, "supervisor")
    ):
        flash(
            "El responsable debe estar activo y tener rol de analista o "
            "supervisor para responder revisiones.",
            "danger",
        )
        return _render(400)

    conflictos = review.conflictos(
        job.id,
        contexto["referencia"].id,
        [ref["event_id"]],
        incluir_bandeja=True,
        user_id=current_user.id,
    )
    if conflictos:
        flash(review.texto_conflicto(conflictos[0]), "warning")
        return redirect(volver)

    formato = request.form.get("formato", "pdf").strip().lower()
    if formato not in ("pdf", "docx"):
        formato = "pdf"
    nota = request.form.get("nota", "").strip()
    cruce = {
        "candidato": candidato,
        "diferencias": (grupo or {}).get("diferencias") or {},
        "criterio": (grupo or {}).get("criterio") or {},
    }
    fila_informe = {
        "fuente": contexto["referencia"].id,
        "evento": ref["event_id"],
        "id_evento_fuente": ref.get("source_event_id", ""),
        "fila_catalogo": fila,
        "fecha_hora": ref.get("event_time", ""),
        "latitud": ref.get("latitude"),
        "longitud": ref.get("longitude"),
        "profundidad_km": ref.get("depth_km"),
        "magnitud": ref.get("magnitude"),
        "magnitud_tipo": ref.get("magnitude_type", ""),
        "analista": (candidato or {}).get("analista", ""),
        "cruce_eventquery": contexto.get("cruce", "sin_evaluar"),
        "sospechoso": "Desconocido",
        "prioridad": "Publicación",
        "motivo": "publicacion",
        "motivo_prioridad": "Publicación",
        "fuerza": "",
        "patron": "sin_fase",
        "contexto": "",
        "n_usadas": "",
        "max_residual_usado": "",
        "kind": "publicacion",
        "cruce": cruce,
        "ondas": {},
    }
    if request.form.get("accion") == "bandeja":
        try:
            review_drafts.agregar(
                job.id,
                current_user.id,
                {
                    "fila": fila_informe,
                    "nota": nota,
                    "assigned_to_id": asignado.id,
                    "kind": "publicacion",
                },
            )
        except review_drafts.BandejaError as exc:
            flash(str(exc), "danger")
            return _render(503)
        flash("Evento agregado a la bandeja de revisión.", "success")
        return redirect(_url_bandeja(job, volver, "Volver al listado"))

    report_id = uuid4().hex
    estado = {
        "job_id": job.id,
        "user_id": current_user.id,
        "assigned_to_id": asignado.id,
        "fuente": contexto["referencia"].id,
        "formato": formato,
        "nota": nota,
        "kind": "publicacion",
        "notified_at": utcnow().isoformat(),
        "base_url": request.host_url.rstrip("/"),
        "filas": [fila_informe],
        "estado": "en_cola",
        "progreso": 0,
        "paso": "Encolando…",
    }
    try:
        review_reports.guardar_estado(report_id, estado)
        from tasks.reports import generar_informe_revision

        generar_informe_revision.delay(report_id)
    except Exception as exc:  # noqa: BLE001 - Redis o Celery no disponibles
        review_reports.borrar_estado(report_id)
        flash(f"No se pudo encolar la solicitud: {exc}", "danger")
        return _render(503)

    registrar(
        "revision.solicitar",
        f"job:{job.id}",
        {
            "fuente": contexto["referencia"].id,
            "eventos": [ref["event_id"]],
            "formato": formato,
            "asignado": asignado.id,
            "kind": "publicacion",
            "estado": "borrador",
        },
    )
    flash(
        "Borrador de publicación en preparación. Aparecerá en Revisiones "
        "para revisar el PDF antes de enviarlo.",
        "success",
    )
    return redirect(volver)


@panels_bp.route(
    "/jobs/<job_id>/paneles/revision-local",
    methods=["GET", "POST"],
)
@login_required
@permiso_requerido("paneles.ver")
def revision_local(job_id: str):
    """Solicitud de revisión de una solución local desde Paneles."""
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    fuente = str(request.values.get("fuente") or "").strip()
    evento_id = str(request.values.get("evento") or "").strip()
    definicion = fuentes_manifest.por_id(fuente)
    if not fuente or not evento_id or definicion is None or definicion.derived:
        abort(404)
    workspace = ruta_workspace(job.id)
    eventos = canonical.leer_canonico(workspace, fuente)
    ref = next(
        (evento for evento in eventos if evento.get("event_id") == evento_id),
        None,
    )
    if ref is None:
        abort(404)
    indice = next(
        (
            fila
            for fila in indicios.leer_indicios(workspace, fuente)
            if fila.get("evento") == evento_id
        ),
        None,
    )
    ondas = availability.resumen_eventos(
        workspace, fuente, [evento_id]
    ).get(evento_id, {})
    datos_cruce = indicios.leer_detalle_cruce(workspace)
    grupo = next(
        (
            item
            for item in (datos_cruce.get("sin_cruce") or {}).get("eventos") or []
            if (item.get("candidato") or {}).get("evento_local") == evento_id
            and (item.get("candidato") or {}).get("fuente") == fuente
        ),
        None,
    )
    atribucion_cruce = indicios.atribucion_eventquery(
        workspace, fuente, ref
    )
    analistas = review.usuarios_analistas()
    codigo = (indice or {}).get("analista") or ref.get("analyst") or ""
    sugerido = _usuario_por_codigo(codigo, analistas)
    volver = _volver_panel(job, request.values)
    volver_etiqueta = _volver_etiqueta(request.values)

    def _render(estado_http: int = 200):
        return (
            render_template(
                "panels/revision_local.html",
                job=job,
                fuente=fuente,
                etiqueta_fuente=fuentes_manifest.etiqueta(fuente),
                ref=ref,
                indice=indice,
                ondas=ondas,
                grupo=grupo,
                atribucion_cruce=atribucion_cruce,
                candidato=(grupo or {}).get("candidato"),
                sugerido=sugerido,
                supervisores_copia=review.supervisores_con_correo(),
                volver=volver,
                volver_etiqueta=volver_etiqueta,
                dataset=request.values.get("dataset", ""),
                grupo_panel=request.values.get("grupo", ""),
                ident=request.values.get("ident", ""),
            ),
            estado_http,
        )

    if request.method != "POST":
        return _render()

    if sugerido is None or not sugerido.active:
        flash(
            "El evento no tiene un analista con usuario activo.",
            "danger",
        )
        return _render(400)

    conflictos = review.conflictos(
        job.id,
        fuente,
        [evento_id],
        incluir_bandeja=True,
        user_id=current_user.id,
    )
    if conflictos:
        flash(review.texto_conflicto(conflictos[0]), "warning")
        return redirect(volver)

    formato = request.form.get("formato", "pdf").strip().lower()
    if formato not in ("pdf", "docx"):
        formato = "pdf"
    nota = request.form.get("nota", "").strip()
    if indice:
        fila_informe = dict(indice)
    else:
        raw = ref.get("raw") or {}
        fila_informe = {
            "fuente": fuente,
            "evento": evento_id,
            "id_evento_fuente": ref.get("source_event_id", ""),
            "fila_catalogo": ref.get("raw_index"),
            "fecha_hora": ref.get("event_time", ""),
            "latitud": ref.get("latitude"),
            "longitud": ref.get("longitude"),
            "profundidad_km": ref.get("depth_km"),
            "magnitud": ref.get("magnitude"),
            "magnitud_tipo": ref.get("magnitude_type", ""),
            "analista": ref.get("analyst", ""),
            "region": raw.get("Referencia", ""),
            "cruce_eventquery": "sin_evaluar",
            "sospechoso": "Desconocido",
            "prioridad": "Informativa",
            "motivo": "paneles",
            "motivo_prioridad": "Paneles",
            "fuerza": "",
            "patron": "sin_fase",
            "contexto": "",
            "n_usadas": "",
            "max_residual_usado": "",
        }
    fila_informe["kind"] = "solucion"
    fila_informe["ondas"] = ondas or {}
    if atribucion_cruce is not None:
        fila_informe["cruce_eventquery"] = "con_cruce"
        fila_informe["cruce"] = atribucion_cruce
    elif grupo:
        fila_informe["cruce"] = {
            "candidato": grupo.get("candidato"),
            "diferencias": grupo.get("diferencias") or {},
            "criterio": grupo.get("criterio") or {},
        }
    if request.form.get("accion") == "bandeja":
        try:
            review_drafts.agregar(
                job.id,
                current_user.id,
                {
                    "fila": fila_informe,
                    "nota": nota,
                    "assigned_to_id": sugerido.id,
                    "kind": "solucion",
                },
            )
        except review_drafts.BandejaError as exc:
            flash(str(exc), "danger")
            return _render(503)
        flash("Evento agregado a la bandeja de revisión.", "success")
        return redirect(_url_bandeja(job, volver, "Volver al listado"))

    report_id = uuid4().hex
    estado = {
        "job_id": job.id,
        "user_id": current_user.id,
        "assigned_to_id": sugerido.id,
        "fuente": fuente,
        "formato": formato,
        "nota": nota,
        "kind": "solucion",
        "notified_at": utcnow().isoformat(),
        "base_url": request.host_url.rstrip("/"),
        "filas": [fila_informe],
        "estado": "en_cola",
        "progreso": 0,
        "paso": "Encolando…",
    }
    try:
        review_reports.guardar_estado(report_id, estado)
        from tasks.reports import generar_informe_revision

        generar_informe_revision.delay(report_id)
    except Exception as exc:  # noqa: BLE001 - Redis o Celery no disponibles
        review_reports.borrar_estado(report_id)
        flash(f"No se pudo encolar la solicitud: {exc}", "danger")
        return _render(503)

    registrar(
        "revision.solicitar",
        f"job:{job.id}",
        {
            "fuente": fuente,
            "eventos": [evento_id],
            "formato": formato,
            "asignado": sugerido.id,
            "kind": "solucion",
            "estado": "borrador",
        },
    )
    flash(
        "Borrador de revisión en preparación. Aparecerá en Revisiones para "
        "revisar el PDF antes de enviarlo.",
        "success",
    )
    return redirect(volver)


def _bandeja_items(job: Job) -> list[dict]:
    try:
        return review_drafts.listar(job.id, current_user.id)
    except review_drafts.BandejaError as exc:
        flash(str(exc), "danger")
        return []


def _destino_bandeja(job: Job):
    volver = str(request.values.get("volver") or "").strip()
    etiqueta = str(
        request.values.get("volver_etiqueta") or ""
    ).strip()
    if not volver.startswith("/") or volver.startswith("//"):
        volver = url_for("panels.index", job_id=job.id)
        etiqueta = "Volver a Paneles"
    return volver, etiqueta or "Volver a Paneles"


def _url_bandeja(job: Job, volver: str, etiqueta: str) -> str:
    parametros = {"job_id": job.id}
    if volver:
        parametros["volver"] = volver
    if etiqueta:
        parametros["volver_etiqueta"] = etiqueta
    return url_for("panels.bandeja", **parametros)


def _contexto_bandeja(job: Job) -> dict:
    items = _bandeja_items(job)
    # Completa el ID de fuente en ítems antiguos que solo guardaron el interno.
    eventos_por_fuente: dict[str, dict[str, dict]] = {}
    for item in items:
        fila = item.get("fila")
        if not isinstance(fila, dict):
            continue
        if fila.get("id_evento_fuente") or not fila.get("evento"):
            continue
        fuente = str(fila.get("fuente") or "")
        if not fuente:
            continue
        indice = eventos_por_fuente.get(fuente)
        if indice is None:
            indice = {
                str(evento.get("event_id") or ""): evento
                for evento in canonical.leer_canonico(
                    ruta_workspace(job.id), fuente
                )
            }
            eventos_por_fuente[fuente] = indice
        canonico = indice.get(str(fila.get("evento")))
        if canonico:
            fila["id_evento_fuente"] = canonico.get("source_event_id") or ""
    usuarios = {
        usuario.id: usuario
        for usuario in db.session.execute(db.select(User)).scalars()
    }
    grupos: dict[int | None, list[dict]] = {}
    for item in items:
        grupos.setdefault(item.get("assigned_to_id"), []).append(item)
    try:
        ttl = review_drafts.ttl_restante(job.id, current_user.id)
    except review_drafts.BandejaError:
        ttl = 0
    volver, volver_etiqueta = _destino_bandeja(job)
    return {
        "job": job,
        "items": items,
        "grupos": grupos,
        "usuarios": usuarios,
        "supervisores_copia": review.supervisores_con_correo(),
        "pendientes": sum(
            1 for item in items if item.get("estado") != "enviando"
        ),
        "ttl_horas": ttl // 3600,
        "ttl_minutos": (ttl % 3600) // 60,
        "volver": volver,
        "volver_etiqueta": volver_etiqueta,
    }


@panels_bp.get("/jobs/<job_id>/paneles/bandeja/fragmento")
@login_required
@permiso_requerido("paneles.ver")
def bandeja_fragmento(job_id: str):
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    return render_template(
        "panels/_bandeja_contenido.html",
        **_contexto_bandeja(job),
    )


@panels_bp.get("/jobs/<job_id>/paneles/bandeja")
@login_required
@permiso_requerido("paneles.ver")
def bandeja(job_id: str):
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    return render_template(
        "panels/bandeja.html",
        **_contexto_bandeja(job),
    )


@panels_bp.post("/jobs/<job_id>/paneles/bandeja/quitar")
@login_required
@permiso_requerido("paneles.ver")
def bandeja_quitar(job_id: str):
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    volver, volver_etiqueta = _destino_bandeja(job)
    fuente = str(request.form.get("fuente") or "").strip()
    evento = str(request.form.get("evento") or "").strip()
    try:
        review_drafts.quitar(job.id, current_user.id, fuente, evento)
    except review_drafts.BandejaError as exc:
        flash(str(exc), "danger")
    return redirect(_url_bandeja(job, volver, volver_etiqueta))


@panels_bp.post("/jobs/<job_id>/paneles/bandeja/vaciar")
@login_required
@permiso_requerido("paneles.ver")
def bandeja_vaciar(job_id: str):
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    volver, volver_etiqueta = _destino_bandeja(job)
    try:
        review_drafts.vaciar(job.id, current_user.id)
        flash("Bandeja vaciada.", "success")
    except review_drafts.BandejaError as exc:
        flash(str(exc), "danger")
    return redirect(_url_bandeja(job, volver, volver_etiqueta))


@panels_bp.post("/jobs/<job_id>/paneles/bandeja/enviar")
@login_required
@permiso_requerido("paneles.ver")
def bandeja_enviar(job_id: str):
    job = _job_panel(job_id)
    if not tiene_permiso(current_user, "revisiones.crear"):
        abort(403)
    volver, volver_etiqueta = _destino_bandeja(job)
    items = [
        item
        for item in _bandeja_items(job)
        if item.get("estado") != "enviando"
    ]
    if not items:
        flash("No hay eventos pendientes en la bandeja.", "warning")
        return redirect(_url_bandeja(job, volver, volver_etiqueta))
    formato = request.form.get("formato", "pdf").strip().lower()
    if formato not in ("pdf", "docx"):
        formato = "pdf"
    for item in items:
        fila = item.get("fila") or {}
        clave = (
            f"{fila.get('fuente') or ''}|{fila.get('evento') or ''}"
        )
        valor = request.form.get(f"nota__{clave}")
        if valor is not None:
            item["nota"] = valor.strip()
    maximo = int(
        current_app.config.get("RCS_INFORME_MAX_EVENTOS", 50) or 50
    )
    usuarios = {
        usuario.id: usuario
        for usuario in db.session.execute(db.select(User)).scalars()
    }
    grupos: dict[int, list[dict]] = {}
    for item in items:
        asignado = item.get("assigned_to_id")
        if asignado is None:
            continue
        grupos.setdefault(int(asignado), []).append(item)

    enviados = 0
    solicitudes = 0
    for asignado_id, grupo in grupos.items():
        usuario = usuarios.get(asignado_id)
        nombre = usuario.username if usuario else f"usuario {asignado_id}"
        if len(grupo) > maximo:
            flash(
                f"{nombre}: {len(grupo)} eventos superan el máximo de "
                f"{maximo}. No se envió ese grupo.",
                "warning",
            )
            continue
        if (
            usuario is None
            or not usuario.active
            or not tiene_permiso(usuario, "revisiones.responder")
            or not (
                tiene_rol(usuario, "analista")
                or tiene_rol(usuario, "supervisor")
            )
        ):
            flash(
                f"{nombre} no está activo o no tiene rol para responder.",
                "warning",
            )
            continue
        filas = []
        validos = []
        kinds = set()
        for item in grupo:
            fila = item.get("fila") or {}
            conflictos = review.conflictos(
                job.id,
                fila.get("fuente"),
                [fila.get("evento")],
                incluir_bandeja=True,
                user_id=current_user.id,
                excluir_bandeja_user_id=current_user.id,
            )
            if conflictos:
                flash(
                    f"{fila.get('evento')}: "
                    f"{review.texto_conflicto(conflictos[0])}",
                    "warning",
                )
                continue
            filas.append(fila)
            validos.append(item)
            kinds.add(str(item.get("kind") or "solucion"))
        if not filas:
            continue
        notas = []
        for item in validos:
            fila = item.get("fila") or {}
            nota_evento = str(item.get("nota") or "").strip()
            if not nota_evento:
                continue
            etiqueta = (
                fila.get("id_evento_fuente")
                or fila.get("evento")
                or "evento"
            )
            notas.append(f"Evento {etiqueta}: {nota_evento}")
        nota_solicitud = "\n".join(notas)
        kind = next(iter(kinds)) if len(kinds) == 1 else "mixta"
        report_id = uuid4().hex
        estado = {
            "job_id": job.id,
            "user_id": current_user.id,
            "assigned_to_id": asignado_id,
            "fuente": filas[0].get("fuente", ""),
            "formato": formato,
            "nota": nota_solicitud,
            "kind": kind,
            "bandeja": True,
            "notified_at": utcnow().isoformat(),
            "base_url": request.host_url.rstrip("/"),
            "filas": filas,
            "estado": "en_cola",
            "progreso": 0,
            "paso": "Encolando…",
        }
        try:
            review_reports.guardar_estado(report_id, estado)
            from tasks.reports import generar_informe_revision

            generar_informe_revision.delay(report_id)
        except Exception as exc:  # noqa: BLE001 - Redis o Celery no disponibles
            review_reports.borrar_estado(report_id)
            flash(f"No se pudo encolar para {nombre}: {exc}", "danger")
            continue
        try:
            review_drafts.marcar_enviando(
                job.id,
                current_user.id,
                {review_drafts.claves(item) for item in validos},
                report_id,
            )
        except review_drafts.BandejaError as exc:
            flash(
                f"La solicitud se encoló, pero no se pudo marcar en la "
                f"bandeja: {exc}",
                "warning",
            )
        enviados += len(filas)
        solicitudes += 1
        registrar(
            "revision.solicitar",
            f"job:{job.id}",
            {
                "fuente": filas[0].get("fuente", ""),
                "eventos": [fila.get("evento") for fila in filas],
                "formato": formato,
                "asignado": asignado_id,
                "kind": kind,
                "estado": "borrador",
            },
        )
    if enviados:
        flash(
            f"{enviados} evento(s) en {solicitudes} borrador(es). "
            "Revise cada PDF en Revisiones y envíe la solicitud.",
            "success",
        )
    else:
        flash("No se envió ningún evento.", "warning")
    return redirect(_url_bandeja(job, volver, volver_etiqueta))


def _datos_panel_vista(
    job: Job, dataset: str, tipo: str = "", fuente: str = ""
) -> dict:
    """Datos y vista del panel para el índice y su carga diferida."""
    workspace = ruta_workspace(job.id)
    if dataset == "observaciones":
        if tipo not in TIPOS_VALIDOS:
            tipo = ""
        if fuente not in _fuentes_observaciones():
            fuente = ""
    else:
        tipo = ""
        fuente = ""

    datos_completos = panels.filtrar_por_analista(
        panels.cargar(workspace, dataset), current_user
    )
    resumen_conteos = panels.conteos(datos_completos)
    datos = panels.filtrar(datos_completos, tipo or None, fuente or None)
    volver = _url_panel(job.id, dataset, tipo=tipo, fuente=fuente)
    antecedentes = _antecedentes_panel(workspace, datos["eventos"])
    eventos_vista = _eventos_vista(
        job,
        datos["eventos"],
        volver,
        antecedentes,
        volver_por_evento=lambda evento: _volver_panel_evento(
            job, dataset, tipo, fuente, evento, volver
        ),
    )
    _adjuntar_revisiones(job, eventos_vista)
    fuentes_sin_calidad = sorted(antecedentes[7])
    analistas = sorted(
        {
            _analista_evento(evento)
            for evento in eventos_vista
            if _analista_evento(evento)
        }
    )
    hay_sin_analista = any(
        not _analista_evento(evento) for evento in eventos_vista
    )
    analista_actual = request.args.get("analista", "").strip()
    if analista_actual == "__sin__":
        if not hay_sin_analista:
            analista_actual = ""
    elif analista_actual and analista_actual not in analistas:
        analista_actual = ""
    mostrar_cruce = any(
        not evento.get("es_referencia") for evento in datos["eventos"]
    )
    solo_cruce = mostrar_cruce and request.args.get("cruce") == "1"
    solo_sospechosos = request.args.get("sospechosos") == "1"
    eventos_filtrados = _filtrar_eventos_panel(
        eventos_vista,
        cruce=solo_cruce,
        sospechosos=solo_sospechosos,
        analista=analista_actual,
    )
    resumen_visible = panels.resumir_visibles(datos, eventos_filtrados)
    _adjuntar_solicitudes_grupos(resumen_visible, eventos_filtrados)
    filtros_grupo = {
        clave: valor
        for clave, valor in (
            ("cruce", "1" if solo_cruce else ""),
            ("sospechosos", "1" if solo_sospechosos else ""),
            ("analista", analista_actual),
        )
        if valor
    }
    datos_vista = {
        clave: valor for clave, valor in datos.items() if clave != "eventos"
    }
    datos_vista["eventos"] = eventos_vista
    datos_vista["mostrar_cruce"] = mostrar_cruce
    datos_vista["etiqueta_referencia"] = etiqueta_mostrada(
        job, fuentes_manifest.referencia().id
    )
    datos_vista["mostrar_analista"] = bool(analistas or hay_sin_analista)
    datos_vista["es_referencia"] = any(
        evento.get("es_referencia") for evento in datos["eventos"]
    )
    datos_vista["tiene_soluciones_locales"] = any(
        evento.get("soluciones_senal") for evento in eventos_vista
    )
    datos_vista["total_visible"] = resumen_visible["total"]
    datos_vista["con_perfil_visible"] = resumen_visible["con_perfil"]
    datos_vista["sin_perfil_visible"] = resumen_visible["sin_perfil"]
    datos_vista["sospechosos_visible"] = resumen_visible["sospechosos"]
    datos_vista["percibidos_visible"] = resumen_visible["percibidos"]
    datos_vista["muestra_percibidos"] = resumen_visible[
        "muestra_percibidos"
    ]
    datos_vista["perfiles"] = resumen_visible["perfiles"]
    datos_vista["territorios"] = resumen_visible["territorios"]
    datos_vista["solo_cruce"] = solo_cruce
    datos_vista["solo_sospechosos"] = solo_sospechosos
    datos_vista["filtros_grupo"] = filtros_grupo
    datos_vista["puede_ver_revisiones"] = tiene_permiso(
        current_user, "revisiones.ver"
    )
    return {
        "workspace": workspace,
        "tipo": tipo,
        "fuente": fuente,
        "datos_completos": datos_completos,
        "resumen_conteos": resumen_conteos,
        "datos": datos,
        "datos_vista": datos_vista,
        "volver": volver,
        "fuentes_sin_calidad": fuentes_sin_calidad,
        "analistas": analistas,
        "hay_sin_analista": hay_sin_analista,
        "analista_actual": analista_actual,
        "mostrar_cruce": mostrar_cruce,
        "solo_cruce": solo_cruce,
        "solo_sospechosos": solo_sospechosos,
        "filtros_grupo": filtros_grupo,
    }


CAMPOS_EVENTO_PANEL = (
    "along_km",
    "analista",
    "analista_canonico",
    "atribucion_publicacion",
    "azimutal_gap",
    "cambio_preferencia",
    "candidato_local",
    "color",
    "contexto",
    "cruce_aplica",
    "cruce_eventquery",
    "cruce_no_preferente",
    "cruce_preferencia",
    "cruce_preferente",
    "es_referencia",
    "evento",
    "evento_id",
    "extremo",
    "fecha",
    "fila_catalogo",
    "fuente",
    "fuente_etiqueta",
    "fuerza",
    "id",
    "id_evento_fuente",
    "inventario_disponible",
    "lat",
    "lon",
    "mag",
    "max_residual_usado",
    "mina",
    "n_disponibles",
    "n_usadas",
    "patron",
    "percibido",
    "perfil",
    "picks_distancias",
    "picks_estaciones",
    "picks_fases_no_usadas",
    "picks_min_distancia",
    "picks_no_usadas",
    "picks_prioridad",
    "picks_senal_actualizado",
    "picks_senal_debiles_n",
    "picks_senal_detalle",
    "picks_senal_estaciones",
    "picks_senal_estado",
    "picks_senal_n",
    "picks_senal_solo_p_n",
    "picks_senal_solo_s_n",
    "picks_sin_picar",
    "picks_total",
    "posible_relacion_sin_cruce",
    "prioridad",
    "prof",
    "residual_mediana",
    "revision",
    "revision_info",
    "revision_solicitudes",
    "revision_url",
    "senal_evento_id",
    "senal_fuente",
    "senal_pendiente",
    "sin_cruce",
    "solucion",
    "soluciones_senal",
    "sospechoso",
    "territorio",
    "tipo",
    "tipo_observacion",
    "url",
    "wadati_calidad",
    "wadati_dispersion",
    "wadati_n",
    "wadati_r2",
    "wadati_vp_vs",
)

DEFECTOS_EVENTO_PANEL = {
    campo: "" for campo in CAMPOS_EVENTO_PANEL
}
DEFECTOS_EVENTO_PANEL.update(
    {
        "along_km": None,
        "atribucion_publicacion": None,
        "cambio_preferencia": None,
        "candidato_local": None,
        "cruce_aplica": False,
        "cruce_no_preferente": False,
        "cruce_preferencia": None,
        "cruce_preferente": None,
        "es_referencia": False,
        "mina": None,
        "n_disponibles": None,
        "n_usadas": None,
        "perfil": None,
        "picks_distancias": {},
        "picks_fases_no_usadas": 0,
        "picks_no_usadas": 0,
        "picks_senal_debiles_n": 0,
        "picks_senal_detalle": {},
        "picks_senal_n": 0,
        "picks_senal_solo_p_n": 0,
        "picks_senal_solo_s_n": 0,
        "picks_sin_picar": 0,
        "picks_total": 0,
        "revision_info": None,
        "revision_solicitudes": [],
        "posible_relacion_sin_cruce": None,
        "senal_pendiente": False,
        "sin_cruce": False,
        "soluciones_senal": [],
        "sospechoso": False,
        "territorio": None,
    }
)


def _es_defecto_panel(valor, defecto) -> bool:
    if isinstance(defecto, bool):
        return valor is defecto
    if defecto is None:
        return valor is None
    if isinstance(defecto, (dict, list, str)):
        return valor == defecto
    if isinstance(defecto, (int, float)) and not isinstance(defecto, bool):
        return (
            isinstance(valor, (int, float))
            and not isinstance(valor, bool)
            and valor == defecto
        )
    return False


def _compactar_datos_panel(datos_vista: dict) -> dict:
    """Serializa los eventos en columnas dispersas para reducir el payload."""
    eventos = datos_vista.get("eventos") or []
    filas = []
    for evento in eventos:
        fila = []
        for indice, campo in enumerate(CAMPOS_EVENTO_PANEL):
            if campo not in evento:
                continue
            valor = evento[campo]
            defecto = DEFECTOS_EVENTO_PANEL[campo]
            if _es_defecto_panel(valor, defecto):
                continue
            fila.extend([indice, valor])
        filas.append(fila)
    compacto = {
        clave: valor
        for clave, valor in datos_vista.items()
        if clave != "eventos"
    }
    compacto["campos_evento"] = list(CAMPOS_EVENTO_PANEL)
    compacto["defectos_evento"] = DEFECTOS_EVENTO_PANEL
    compacto["eventos"] = filas
    return compacto


def _serializar_json_panel(valor):
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    raise TypeError(
        f"Object of type {type(valor).__name__} is not JSON serializable"
    )


def _respuesta_json_panel(payload: dict) -> Response:
    cuerpo = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        default=_serializar_json_panel,
    ).encode("utf-8")
    cabeceras = {"Cache-Control": "no-store"}
    if "gzip" in request.headers.get("Accept-Encoding", "").lower():
        cuerpo = gzip.compress(cuerpo, compresslevel=6)
        cabeceras["Content-Encoding"] = "gzip"
        cabeceras["Vary"] = "Accept-Encoding"
    return Response(cuerpo, mimetype="application/json", headers=cabeceras)


@panels_bp.get("/jobs/<job_id>/paneles/datos")
@login_required
@permiso_requerido("paneles.ver")
def datos_panel(job_id: str):
    """Datos del panel cargados bajo demanda y en formato compacto."""
    job = _job_panel(job_id)
    workspace = ruta_workspace(job.id)
    opciones = panels.datasets_disponibles(workspace)
    claves = [opcion["clave"] for opcion in opciones]
    dataset = request.args.get("dataset") or (claves[0] if claves else "")
    if dataset not in claves:
        abort(404)
    ctx = _datos_panel_vista(
        job,
        dataset,
        request.args.get("tipo", ""),
        request.args.get("fuente", ""),
    )
    return _respuesta_json_panel(
        _compactar_datos_panel(ctx["datos_vista"])
    )


@panels_bp.get("/jobs/<job_id>/paneles/perfil/<ident>/grafico")
@login_required
@permiso_requerido("paneles.ver")
def perfil_grafico(job_id: str, ident: str):
    """Series de topografía y slab de un perfil, cargadas bajo demanda."""
    _job_panel(job_id)
    datos = panels.perfiles_grafico([ident])
    if ident not in datos:
        abort(404)
    return _respuesta_json_panel(datos)


@panels_bp.get("/jobs/<job_id>/paneles")
@login_required
@permiso_requerido("paneles.ver")
def index(job_id: str):
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    if not puede_ver_trabajo(job, current_user):
        abort(403)

    workspace = ruta_workspace(job.id)
    opciones = panels.datasets_disponibles(workspace)
    if not opciones:
        abort(404)

    claves = [opcion["clave"] for opcion in opciones]
    dataset = request.args.get("dataset") or claves[0]
    if dataset not in claves:
        abort(404)

    ctx = _datos_panel_vista(
        job,
        dataset,
        request.args.get("tipo", ""),
        request.args.get("fuente", ""),
    )
    tipo = ctx["tipo"]
    fuente = ctx["fuente"]
    resumen_conteos = ctx["resumen_conteos"]
    fuentes_tipo = (
        resumen_conteos["fuentes_por_tipo"].get(tipo, {})
        if tipo
        else resumen_conteos["fuentes_todos"]
    )
    # Una fuente o un tipo válidos se conservan aunque no tengan coincidencias:
    # el usuario debe poder abrir la pestaña vacía y ver el aviso, en lugar de
    # volver silenciosamente a "Todas".

    datos = ctx["datos"]

    grupo_inicial = request.args.get("grupo", "")
    ident_inicial = request.args.get("ident", "")
    if grupo_inicial == "perfil":
        validos = {perfil["id"] for perfil in datos["perfiles"]}
    elif grupo_inicial == "territorio":
        validos = {territorio["nombre"] for territorio in datos["territorios"]}
    else:
        validos = set()
    if ident_inicial not in validos:
        grupo_inicial = ""
        ident_inicial = ""

    total_todos = sum(resumen_conteos["tipos"].values())
    if fuente:
        total_todos_fuente = resumen_conteos["fuentes_todos"].get(fuente, 0)
    else:
        total_todos_fuente = total_todos

    tipos_tabs = [
        {
            "clave": "",
            "titulo": "Todos",
            "total": total_todos_fuente,
            "activo": not tipo,
            "url": _url_panel(job.id, dataset, fuente=fuente),
        }
    ]
    for clave, _titulo in panels.TIPOS.items():
        if fuente:
            total = resumen_conteos["fuentes_por_tipo"][clave].get(fuente, 0)
        else:
            total = resumen_conteos["tipos"][clave]
        tipos_tabs.append(
            {
                "clave": clave,
                "titulo": TIPOS_PLURAL.get(clave, clave),
                "total": total,
                "activo": tipo == clave,
                # Siempre clickeable: con 0 se muestra el estado vacío.
                "url": _url_panel(
                    job.id, dataset, tipo=clave, fuente=fuente
                ),
            }
        )

    fuentes_tabs = []
    if dataset == "observaciones":
        fuentes_tabs.append(
            {
                "clave": "",
                "titulo": "Todas",
                "total": sum(fuentes_tipo.values()),
                "activo": not fuente,
                "url": _url_panel(job.id, dataset, tipo=tipo),
            }
        )
        for clave in _fuentes_observaciones():
            total = fuentes_tipo.get(clave, 0)
            fuentes_tabs.append(
                {
                    "clave": clave,
                    "titulo": panels.etiqueta_fuente(clave),
                    "total": total,
                    "activo": fuente == clave,
                    # Eventquery puede tener 0 eventos y aun así debe abrirse.
                    "url": _url_panel(
                        job.id, dataset, tipo=tipo, fuente=clave
                    ),
                }
            )

    tipo_titulo = _titulo_tipo(tipo)
    fuente_titulo = _titulo_fuente(fuente)

    volver = ctx["volver"]
    fuentes_sin_calidad = ctx["fuentes_sin_calidad"]
    analistas = ctx["analistas"]
    hay_sin_analista = ctx["hay_sin_analista"]
    analista_actual = ctx["analista_actual"]
    datos_vista = ctx["datos_vista"]
    perfil_inicial = ""
    if grupo_inicial == "perfil":
        perfil_inicial = ident_inicial
    elif not grupo_inicial and datos["perfiles"]:
        perfil_inicial = datos["perfiles"][0]["id"]
    solicitudes_iniciales = _solicitudes_iniciales(
        datos_vista, grupo_inicial, ident_inicial
    )
    puede_analizar_senal = (
        availability.configurada()
        and tiene_permiso(current_user, "trabajos.crear")
        and tiene_permiso(current_user, "resultados.ver")
    )

    parametros_datos = {"dataset": dataset}
    if tipo:
        parametros_datos["tipo"] = tipo
    if fuente:
        parametros_datos["fuente"] = fuente
    if analista_actual:
        parametros_datos["analista"] = analista_actual
    if ctx["solo_cruce"]:
        parametros_datos["cruce"] = "1"
    if ctx["solo_sospechosos"]:
        parametros_datos["sospechosos"] = "1"
    puede_crear_revision = tiene_permiso(current_user, "revisiones.crear")
    bandeja_total = 0
    if puede_crear_revision:
        try:
            bandeja_total = len(
                review_drafts.listar(job.id, current_user.id)
            )
        except review_drafts.BandejaError:
            bandeja_total = 0

    return render_template(
        "panels/index.html",
        job=job,
        datos=datos_vista,
        opciones=opciones,
        dataset=dataset,
        datos_url=url_for(
            "panels.datos_panel",
            job_id=job.id,
            **parametros_datos,
        ),
        grafico_url=url_for(
            "panels.perfil_grafico",
            job_id=job.id,
            ident="__PERFIL__",
        ),
        perfiles_grafico=(
            panels.perfiles_grafico([perfil_inicial])
            if perfil_inicial
            else {}
        ),
        tipo_actual=tipo,
        fuente_actual=fuente,
        tipo_titulo=tipo_titulo,
        fuente_titulo=fuente_titulo,
        tipos_tabs=tipos_tabs,
        fuentes_tabs=fuentes_tabs,
        mostrar_filtros=(dataset == "observaciones"),
        # Con 0 eventos no conviene saltar al listado vacío: así el aviso de
        # "No hay eventos" queda a la vista junto al filtro seleccionado.
        scroll_listado=bool((tipo or fuente) and datos["total"]),
        volver=volver,
        grupo_inicial=grupo_inicial,
        ident_inicial=ident_inicial,
        solicitudes_iniciales=solicitudes_iniciales,
        puede_analizar_senal=puede_analizar_senal,
        puede_crear_revision=puede_crear_revision,
        bandeja_total=bandeja_total,
        puede_ver_revisiones=tiene_permiso(
            current_user, "revisiones.ver"
        ),
        calidad_incompleta=bool(fuentes_sin_calidad),
        fuentes_sin_calidad=fuentes_sin_calidad,
        referencia_vacia=_referencia_vacia(job),
        analistas=analistas,
        hay_sin_analista=hay_sin_analista,
        analista_actual=analista_actual,
        senal_url=url_for(
            "results.analizar_senal_picks", job_id=job.id
        ),
        senal_estado_url=url_for(
            "results.estado_senal_picks",
            job_id=job.id,
            task_id="__TASK__",
        ),
    )


@panels_bp.get(
    "/jobs/<job_id>/paneles/<dataset>/<grupo>/<ident>/mapa.png"
)
@login_required
@permiso_requerido("paneles.ver")
def grupo_mapa(job_id: str, dataset: str, grupo: str, ident: str):
    """PNG del grupo, con fuente, filtros y conteos, sin listado de eventos."""
    job = _job_panel(job_id)
    if grupo not in ("perfil", "territorio"):
        abort(404)
    ctx = _leer_panel(job, dataset)
    ctx["datos"] = panels.filtrar_por_analista(ctx["datos"], current_user)
    detalle = panels.grupo_eventos(ctx["datos"], grupo, ident)
    if detalle is None:
        abort(404)
    antecedentes = _antecedentes_panel(
        ruta_workspace(job.id), detalle["eventos"]
    )
    eventos_vista = _eventos_vista(
        job, detalle["eventos"], "", antecedentes
    )
    mostrar_cruce = any(
        not evento.get("es_referencia") for evento in detalle["eventos"]
    )
    solo_cruce = mostrar_cruce and request.args.get("cruce") == "1"
    solo_sospechosos = request.args.get("sospechosos") == "1"
    analista_actual = request.args.get("analista", "").strip()
    eventos_filtrados = _filtrar_eventos_panel(
        eventos_vista,
        cruce=solo_cruce,
        sospechosos=solo_sospechosos,
        analista=analista_actual,
    )
    detalle_filtrado = {
        **detalle,
        "eventos": eventos_filtrados,
        "resumen": panels.resumen_grupo(
            grupo, ident, eventos_filtrados
        ),
    }
    eventos = [_evento_core(evento) for evento in eventos_filtrados]
    resumen = panels.resumen_grupo_png(
        detalle_filtrado,
        dataset=ctx["dataset"],
        dataset_titulo=ctx["dataset_titulo"],
        tipo_titulo=_titulo_tipo(ctx["tipo"]),
        fuente_titulo=_fuente_titulo_png(ctx),
        job_id=job.id,
    )
    cache_key = "|".join(
        [
            "v3",
            ctx["dataset"],
            grupo,
            ident,
            ctx["tipo"],
            ctx["fuente"],
            _fuente_png(ctx),
            "1" if solo_cruce else "0",
            "1" if solo_sospechosos else "0",
            analista_actual,
            ",".join(
                f"{evento.get('id', '')}:{evento.get('lat')}:{evento.get('lon')}:"
                f"{evento.get('prof')}"
                for evento in eventos_filtrados
            ),
        ]
    )
    png = plots.generar_mapa_grupo(
        ctx["workspace"],
        eventos,
        _fuente_png(ctx),
        resumen,
        cache_key,
        modo="auto" if grupo == "perfil" else "planta",
    )
    return send_file(BytesIO(png), mimetype="image/png", max_age=86400)


@panels_bp.get("/jobs/<job_id>/paneles/<dataset>/<grupo>/<ident>")
@login_required
@permiso_requerido("paneles.ver")
def grupo(job_id: str, dataset: str, grupo: str, ident: str):
    """Detalle interactivo de un perfil o de un territorio sin perfil."""
    job = _job_panel(job_id)
    if grupo not in ("perfil", "territorio"):
        abort(404)
    ctx = _leer_panel(job, dataset)
    ctx["datos"] = panels.filtrar_por_analista(ctx["datos"], current_user)
    detalle = panels.grupo_eventos(ctx["datos"], grupo, ident)
    if detalle is None:
        abort(404)

    filtros_volver = _filtros_panel_actuales()
    volver_paneles = _url_con_filtros(
        _url_panel(
            job.id,
            ctx["dataset"],
            tipo=ctx["tipo"],
            fuente=ctx["fuente"],
            grupo=grupo,
            ident=ident,
        ),
        filtros_volver,
    )
    volver_grupo = _url_con_filtros(
        url_for(
            "panels.grupo",
            job_id=job.id,
            dataset=ctx["dataset"],
            grupo=grupo,
            ident=ident,
            tipo=ctx["tipo"] or None,
            fuente=ctx["fuente"] or None,
        ),
        filtros_volver,
    )
    seleccion = request.args.get("sel", "").strip()
    antecedentes = _antecedentes_panel(
        ruta_workspace(job.id), detalle["eventos"]
    )
    eventos_vista = _eventos_vista(
        job,
        detalle["eventos"],
        volver_grupo,
        antecedentes,
    )
    _adjuntar_revisiones(job, eventos_vista)
    fuentes_sin_calidad = sorted(antecedentes[7])
    mostrar_cruce = any(
        not evento.get("es_referencia") for evento in detalle["eventos"]
    )
    analistas = sorted(
        {
            _analista_evento(evento)
            for evento in eventos_vista
            if _analista_evento(evento)
        }
    )
    hay_sin_analista = any(
        not _analista_evento(evento) for evento in eventos_vista
    )
    analista_actual = request.args.get("analista", "").strip()
    if analista_actual == "__sin__":
        if not hay_sin_analista:
            analista_actual = ""
    elif analista_actual and analista_actual not in analistas:
        analista_actual = ""
    solo_cruce = mostrar_cruce and request.args.get("cruce") == "1"
    solo_sospechosos = request.args.get("sospechosos") == "1"
    eventos_filtrados = _filtrar_eventos_panel(
        eventos_vista,
        cruce=solo_cruce,
        sospechosos=solo_sospechosos,
        analista=analista_actual,
    )
    resumen = panels.resumen_grupo(grupo, ident, eventos_filtrados)
    datos_vista = {
        "total": resumen["eventos"],
        "con_perfil": sum(1 for e in eventos_filtrados if e.get("perfil")),
        "sin_perfil": sum(
            1 for e in eventos_filtrados if not e.get("perfil")
        ),
        "sospechosos": resumen["sospechosos"],
        "con_cruce": sum(
            1
            for e in eventos_filtrados
            if e.get("cruce_eventquery") == "con_cruce"
        ),
        "eventos": eventos_filtrados,
        "resumen": resumen,
        "percibidos": resumen.get("percibidos", 0),
        "muestra_percibidos": bool(resumen.get("tiene_percibidos")),
        "mostrar_cruce": mostrar_cruce,
        "etiqueta_referencia": etiqueta_mostrada(
            job, fuentes_manifest.referencia().id
        ),
        "mostrar_analista": bool(analistas or hay_sin_analista),
        "mostrar_sospechosos": True,
        "es_referencia": any(
            e.get("es_referencia") for e in eventos_filtrados
        ),
        "tiene_soluciones_locales": any(
            e.get("soluciones_senal") for e in eventos_filtrados
        ),
        "solo_cruce": solo_cruce,
        "solo_sospechosos": solo_sospechosos,
    }
    puede_analizar_senal = (
        availability.configurada()
        and tiene_permiso(current_user, "trabajos.crear")
        and tiene_permiso(current_user, "resultados.ver")
    )
    puntos = _puntos_grupo(eventos_filtrados)
    perfil_datos = _perfil_grupo(ident, puntos) if grupo == "perfil" else None
    parametros = _parametros_grupo(job, ctx, grupo, ident)
    url_offline = url_for(
        "panels.grupo", **{**parametros, "mapa": "offline"}
    )
    url_online = url_for(
        "panels.grupo", **{**parametros, "mapa": "online"}
    )
    historico_activo = bool(
        perfil_datos and request.args.get("historico") == "1"
    )
    historico = None
    if historico_activo:
        perfil = panels.perfil_historico(ident)
        if perfil is not None:
            historico = historico_datos(perfil)
    url_mapa = url_for(
        "panels.grupo_mapa", **parametros
    )
    try:
        bandeja_total = len(review_drafts.listar(job.id, current_user.id))
    except review_drafts.BandejaError:
        bandeja_total = 0
    return render_template(
        "panels/grupo.html",
        job=job,
        detalle=detalle,
        datos=datos_vista,
        dataset=ctx["dataset"],
        dataset_titulo=ctx["dataset_titulo"],
        tipo_actual=ctx["tipo"],
        fuente_actual=ctx["fuente"],
        tipo_titulo=_titulo_tipo(ctx["tipo"]),
        fuente_titulo=_fuente_titulo_png(ctx),
        mostrar_filtros=(ctx["dataset"] == "observaciones"),
        puntos_mapa=puntos,
        perfil_datos=perfil_datos,
        tiene_minas=any(evento.get("mina") for evento in eventos_filtrados),
        leyenda_mapa=_leyenda_grupo(puntos),
        mapa_modo=modo_mapa(request.args.get("mapa")),
        url_offline=url_offline,
        url_online=url_online,
        url_mapa=url_mapa,
        puede_exportar=True,
        etiquetas_fuente=fuentes_manifest.etiquetas(),
        historico_activo=historico_activo,
        historico=historico,
        texto_sin_perfil="El grupo no tiene perfil de subducción asignado.",
        titulo_mapa="Mapa interactivo",
        descripcion_mapa=(
            "Planta y perfil del grupo. Haga clic en un evento de cualquiera "
            "de las dos vistas para ver sus parámetros."
        ),
        download_name=f"panel_{grupo}_{ident}.png",
        volver=volver_grupo,
        puede_solicitar=tiene_permiso(current_user, "revisiones.crear"),
        puede_analizar_senal=puede_analizar_senal,
        puede_ver_revisiones=tiene_permiso(
            current_user, "revisiones.ver"
        ),
        calidad_incompleta=bool(fuentes_sin_calidad),
        fuentes_sin_calidad=fuentes_sin_calidad,
        referencia_vacia=_referencia_vacia(job),
        analistas=analistas,
        hay_sin_analista=hay_sin_analista,
        analista_actual=analista_actual,
        senal_url=url_for("results.analizar_senal_picks", job_id=job.id),
        senal_estado_url=url_for(
            "results.estado_senal_picks",
            job_id=job.id,
            task_id="__TASK__",
        ),
        grupo_panel=grupo,
        ident=ident,
        bandeja_total=bandeja_total,
        seleccion=seleccion,
        clave_inicial=seleccion,
        volver_paneles=volver_paneles,
    )


@panels_bp.get("/jobs/<job_id>/paneles/historico/<perfil_id>")
@login_required
@permiso_requerido("paneles.ver")
def historico(job_id: str, perfil_id: str):
    """Sismicidad histórica proyectada al perfil, para los mini perfiles."""
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    if not puede_ver_trabajo(job, current_user):
        abort(403)
    perfil = panels.perfil_historico(perfil_id)
    if perfil is None:
        abort(404)
    return jsonify(historico_datos(perfil))
