"""Tablas de resultados, detalle y exportación."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    after_this_request,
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

from tasks.amplification import ampliar_sin_arribos
from tasks.availability import consultar_disponibilidad
from tasks.celery_app import celery
from tasks.picks_signal import (
    analizar_senal_picks as analizar_senal_picks_task,
)
from tasks.picks_signal import procesar_corrida_senal

from ..domain.catalogs import canonical
from ..domain.catalogs import manifest as fuentes_manifest
from ..domain.catalogs.registry import formato as formato_info
from ..extensions import db
from ..models import Job, PicksSignalRun, utcnow
from ..security import (
    permiso_requerido,
    puede_ver_trabajo,
    tiene_permiso,
    tiene_rol,
)
from ..services import (
    amplification,
    availability,
    catalog_export,
    colores,
    formatting,
    indicios,
    origins,
    panels,
    picks_coverage,
    picks_signal,
    picks_signal_runs,
    preference_changes,
    referencias,
    review,
    review_drafts,
    review_reports,
)
from ..services import (
    catalogo_completo as catalogo_completo_service,
)
from ..services import (
    no_publicados as no_publicados_service,
)
from ..services.analysts import (
    campos_analista,
    codigos_usuario,
    evento_visible,
    usuario_de_fila,
    usuario_restringido,
)
from ..services.attribution import indices_atribucion, texto_analista_probable
from ..services.audit import registrar
from ..services.borders import mapa_fila, texto_frontera_coords
from ..services.detail import (
    clave_evento,
    construir_detalle,
    leer_filas,
    leyenda_detalle,
    puntos_mapa,
    superpuestos,
)
from ..services.history import datos as historico_datos
from ..services.links import url_catalogo_dia
from ..services.maps import modo_mapa
from ..services.minas import mina_cercana
from ..services.plots import (
    altitud_en_perfil,
    clasificar_eventos,
    generar_mapa,
    generar_miniatura,
    mapa_comparacion_cruce,
    marcar_sospechosos,
    perfil_desde_eventos,
    proyectar_en_perfil,
    resumen_mapa,
)
from ..services.results import (
    NO_ACT_COLUMNS,
    TABLAS,
    cargar_indice,
    claves_frontera,
    exportar_csv,
    leer_tabla,
    rep_files,
    rep_grupos,
)
from ..services.results import (
    exportar_seleccionados as exportar_seleccionados_csv,
)
from ..services.sources import etiqueta_mostrada
from ..services.station_review import (
    filas_para_csv,
    filas_visibles,
    fuente_de_fila,
    resolver_evento,
    resolver_evento_en,
    revisar_fila,
    seleccionar_disponibilidad,
)
from ..services.ubicacion import clasificar as clasificar_ubicacion
from ..services.workspace import ruta_workspace

results_bp = Blueprint("results", __name__)

ENDPOINTS = {
    "no_publicados": "results.no_publicados",
    "no_actualizados": "results.no_actualizados",
    "repetidos": "results.repetidos",
    "excluidos": "results.excluidos",
    "catalogos": "results.catalogos",
}

PARAMETROS = {
    "no_publicados": "fuente",
    "no_actualizados": "fuente",
    "repetidos": "clave",
    "excluidos": "fuente",
    "catalogos": "catalogo",
}

TITULOS = {
    "Fecha_Hora": "Fecha y hora",
    "Latitud": "Latitud",
    "Longitud": "Longitud",
    "Prof.": "Prof. (km)",
    "Mag.": "Mag.",
    "Tipo_mag.": "Tipo mag.",
    "Analista": "Analista",
    "Publicado_en": "Publicado en otra fuente",
    "Estado": "Estado",
    "Dt_otra_seg": "Δt otra fuente (s)",
    "Dist_otra_km": "Dist. otra fuente (km)",
    "Analista_otra": "Analista otra fuente",
    "Frontera": "Frontera más cercana",
    "Referencia": "Referencia",
    "Percep.": "Percibido",
    "fecha_hora": "Fecha y hora",
    "latitud": "Latitud",
    "longitud": "Longitud",
    "prof": "Prof. (km)",
    "mag": "Mag.",
    "tipomag": "Tipo mag.",
    "referencia": "Referencia",
    "percibido": "Percibido",
}
TITULOS.update(dict(NO_ACT_COLUMNS))


def _job(job_id: str) -> Job:
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    if not puede_ver_trabajo(job, current_user):
        abort(403)
    return job


def _fuentes_job(job: Job) -> list[str]:
    """Fuentes locales del trabajo, principal primero."""
    locales = {definicion.id: definicion for definicion in fuentes_manifest.locales()}
    pares: list[tuple[str, str]] = []
    for source in job.sources:
        if source.kind in locales:
            pares.append((source.role, source.kind))
    if not pares:
        vistos = set()
        for archivo in job.files:
            if archivo.kind not in locales or archivo.kind in vistos:
                continue
            vistos.add(archivo.kind)
            rol = (
                "local_principal"
                if archivo.kind == fuentes_manifest.default_primary()
                else "local_secundaria"
            )
            pares.append((rol, archivo.kind))
    if not pares:
        # Compatibilidad con trabajos viejos sin job_sources: inferir desde los
        # archivos de resultados ya generados.
        base = ruta_workspace(job.id) / "resultados"
        codigos = set()
        for patron in ("no_publicados_*.csv", "no_actualizados_*.csv"):
            for ruta in base.glob(patron):
                codigo = ruta.stem.split("_", 2)[-1]
                if codigo in locales:
                    codigos.add(codigo)
        for ruta in base.glob("repetidos_*.csv"):
            partes = ruta.stem.split("_")
            if len(partes) > 1 and partes[1] != "publica":
                codigo = partes[1]
                if codigo in locales:
                    codigos.add(codigo)
        predeterminada = fuentes_manifest.default_primary()
        pares = [
            (
                "local_principal" if codigo == predeterminada else "local_secundaria",
                codigo,
            )
            for codigo in codigos
        ]
    if not pares:
        # Último recurso: índice de resultados.
        indice = cargar_indice(ruta_workspace(job.id))
        codigos = set(indice.get("no_publicados", {})) | set(indice.get("no_actualizados", {}))
        referencia = fuentes_manifest.referencia().id
        for clave in indice.get("repetidos", {}):
            if clave.startswith(referencia) or clave.startswith("publica"):
                continue
            codigo = clave.split("_", 1)[0]
            if codigo in locales:
                codigos.add(codigo)
        predeterminada = fuentes_manifest.default_primary()
        pares = [
            (
                "local_principal" if codigo == predeterminada else "local_secundaria",
                codigo,
            )
            for codigo in codigos
        ]
    pares.sort(key=lambda item: 0 if item[0] == "local_principal" else 1)
    return [kind for _rol, kind in pares]


def _alias(job: Job, codigo: str) -> str:
    for source in job.sources:
        if source.kind == codigo:
            return source.alias_mostrado
    return fuentes_manifest.etiqueta(codigo)


def _opciones(tabla: str, job: Job) -> list[tuple[str, str]]:
    if tabla in ("catalogos", "excluidos"):
        indice = cargar_indice(ruta_workspace(job.id))
        if tabla == "catalogos":
            disponibles = indice.get("catalogos") or {}
            orden = [
                definicion.id
                for definicion in fuentes_manifest.fuentes()
                if definicion.id in disponibles
            ]
            return [
                (clave, fuentes_manifest.etiqueta(clave)) for clave in orden
            ]
        disponibles = indice.get("excluidos") or {}
        return [
            (codigo, _alias(job, codigo))
            for codigo in _fuentes_job(job)
            if codigo in disponibles
        ]
    fuentes = _fuentes_job(job)
    if tabla == "repetidos":
        labels = {codigo: _alias(job, codigo) for codigo in fuentes}
        return [(clave, titulo) for clave, _archivo, titulo in rep_files(fuentes, labels)]
    return [(codigo, _alias(job, codigo)) for codigo in fuentes]


def _archivo_tabla(tabla: str, opcion: str, job: Job) -> str | None:
    """Ruta del CSV de la tabla, relativa al workspace.

    Los catálogos viven en ``datos/`` y se resuelven por el índice; las tablas
    derivadas usan el nombre declarado en ``TABLAS``.
    """
    indice = cargar_indice(ruta_workspace(job.id))
    if tabla == "catalogos":
        info = (indice.get("catalogos") or {}).get(opcion)
        return info.get("archivo") if info else None
    if tabla == "excluidos":
        info = (indice.get("excluidos") or {}).get(opcion)
        return info.get("archivo") if info else None
    return TABLAS[tabla]["archivo"].format(clave=opcion)


def _fuente_evento(tabla: str, opcion: str) -> str:
    """Fuente canónica de la fila, incluidas las fuentes de referencia."""
    fuente = fuente_de_fila(tabla, opcion)
    if fuente:
        return fuente
    ids = {definicion.id for definicion in fuentes_manifest.fuentes()}
    return opcion if opcion in ids else ""


def _eventos_canonicos(workspace: Path, fuente: str) -> list[dict]:
    return canonical.leer_canonico(workspace, fuente) if fuente else []


def _anotar_identificadores(
    workspace: Path,
    tabla: str,
    opcion: str,
    filas: list[dict],
) -> str:
    """Agrega el ID interno y el ID de fuente a las filas de una tabla."""
    fuente = _fuente_evento(tabla, opcion)
    eventos = _eventos_canonicos(workspace, fuente)
    for fila in filas:
        evento = resolver_evento_en(eventos, tabla, fila) if eventos else None
        fila["_evento"] = str((evento or {}).get("event_id") or "")
        fila["_id_evento_fuente"] = str(
            (evento or {}).get("source_event_id") or ""
        )
        fila["_fuente"] = fuente
    return fuente


def _anotar_exportacion(workspace: Path, tabla: str, opcion: str):
    """Devuelve el callback que agrega los IDs a una exportación CSV."""
    fuente = _fuente_evento(tabla, opcion)
    eventos = _eventos_canonicos(workspace, fuente)

    def _callback(columnas, filas):
        for fila in filas:
            evento = resolver_evento_en(eventos, tabla, fila) if eventos else None
            fila["ID_fuente"] = str(
                (evento or {}).get("source_event_id") or ""
            )
            fila["ID_interno"] = str((evento or {}).get("event_id") or "")
        return ["ID_fuente", "ID_interno", *columnas], filas

    return _callback


def _orden_numerico(valor) -> float:
    """Convierte un valor formateado (``<0.01``, ``+7.27``) en número."""
    texto = str(valor or "").strip().lstrip("<>=+ ")
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _fecha_orden(valor) -> float:
    try:
        return datetime.fromisoformat(
            str(valor or "").replace("Z", "")
        ).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _panel_catalogo(workspace, fuente: str) -> dict:
    """Panel del catálogo con la clasificación de todos sus eventos."""
    if not fuente:
        return {}
    try:
        return panels.cargar(workspace, f"catalogo_{fuente}")
    except Exception:  # noqa: BLE001 - la lista sigue sin clasificación
        current_app.logger.exception(
            "No se pudo leer el panel del catálogo %s", fuente
        )
        return {}


def _clasificacion_sospechoso(workspace, fuente: str, fila_catalogo) -> dict | None:
    """Reutiliza la clasificación de localización de los módulos existentes."""
    info = (cargar_indice(workspace).get("catalogos") or {}).get(fuente)
    if not info:
        return None
    archivo = info.get("archivo")
    leido = leer_filas(workspace, archivo)
    if leido is None:
        return None
    _columnas, filas = leido
    try:
        indice_fila = int(fila_catalogo)
    except (TypeError, ValueError):
        return None
    if indice_fila < 0 or indice_fila >= len(filas):
        return None
    eventos, perfil = clasificar_eventos(
        "catalogos",
        archivo,
        filas,
        indice_fila,
        opcion=fuente,
    )
    if not eventos:
        return None
    evento = eventos[0]
    return {
        "sospechoso": bool(evento.get("sospechoso")),
        "residuo_km": evento.get("residuo_km"),
        "perp_km": evento.get("perp_km"),
        "along_km": evento.get("along_km"),
        "perfil": (perfil or {}).get("id", "") if perfil else "",
    }


def _bool_desde_texto(valor) -> bool | None:
    if valor == "Sí":
        return True
    if valor == "No":
        return False
    return None


def _estado_cruce_desde_texto(valor) -> bool | None:
    if valor == "con_cruce":
        return True
    if valor == "sin_cruce":
        return False
    return None


def _fila_sospechosa(
    evento: dict,
    fuente: str,
    fila_catalogo,
    con_cruce,
    evaluacion: dict | None = None,
) -> dict:
    """Fila de revisión para una solución sospechosa sin indicios de fase."""
    evaluacion = evaluacion or {}
    n_usadas = evaluacion.get("n_usadas")
    n_disponibles = evaluacion.get("n_disponibles")
    contexto = evaluacion.get("contexto") or ""
    max_residual = evaluacion.get("max_residual_usado")
    if not n_usadas and not n_disponibles:
        n_usadas = ""
        n_disponibles = ""
        contexto = ""
        max_residual = ""
    return {
        "fuente": fuente,
        "evento": evento.get("event_id") or "",
        "id_evento_fuente": evento.get("source_event_id") or "",
        "fecha_hora": evento.get("event_time") or "",
        "latitud": evento.get("latitude", ""),
        "longitud": evento.get("longitude", ""),
        "magnitud": formatting.numero(evento.get("magnitude"), 1),
        "region": (evento.get("raw") or {}).get("region", ""),
        "analista": evento.get("analyst") or "",
        "fila_catalogo": fila_catalogo,
        "cruce_eventquery": (
            "con_cruce"
            if con_cruce
            else ("sin_cruce" if con_cruce is False else "sin_evaluar")
        ),
        "sospechoso": "Sí",
        "sospechoso_residuo_km": None,
        "anomalia": False,
        "fuerza": "",
        "patron": "sin_fase",
        "contexto": contexto,
        "extremo": "",
        "n_disponibles": n_disponibles or "",
        "inventario_disponible": evaluacion.get(
            "inventario_disponible", ""
        ),
        "n_usadas": n_usadas or "",
        "azimutal_gap": evaluacion.get("azimutal_gap", ""),
        "max_residual_usado": max_residual or "",
        "n_outliers": 0,
        "n_fuera_de_orden": 0,
        "n_fuera_de_orden_debiles": 0,
        "n_picks_antes_origen": 0,
        "tipos_indicio": "solución_sospechosa",
        "resumen": "Solución sospechosa",
        "motivo": "sospechosa",
        "revision_prioritaria": "No",
        "prioridad": "Informativa",
        "prioridad_orden": 2,
        "wadati_n": evaluacion.get("wadati_n", ""),
        "wadati_vp_vs": evaluacion.get("wadati_vp_vs", ""),
        "wadati_r2": evaluacion.get("wadati_r2", ""),
        "wadati_dispersion": evaluacion.get("wadati_dispersion", ""),
        "wadati_calidad": evaluacion.get("wadati_calidad", ""),
    }


def _registros_por_evento(registros: list[dict]) -> dict[str, list[dict]]:
    """Agrupa arribos o estaciones por identificador de evento."""
    agrupados: dict[str, list[dict]] = {}
    for registro in registros:
        clave = str(
            registro.get("event_id")
            or registro.get("source_event_id")
            or ""
        ).strip()
        if clave:
            agrupados.setdefault(clave, []).append(registro)
    return agrupados


def _filas_sospechosas_sin_fase(
    workspace,
    fuente: str,
    filas_fase: list[dict],
    datos_panel: dict | None = None,
) -> list[dict]:
    """Soluciones con cruce Eventquery, sospechosas y sin indicio de fase.

    Se leen de la caché de paneles, que ya tiene la clasificación de todo el
    catálogo. Solo se agregan las soluciones con cruce: las sospechosas sin
    cruce y sin fase son calidad de catálogo y quedan en los paneles.
    """
    if not fuente:
        return []
    definicion = fuentes_manifest.por_id(fuente)
    if definicion is not None and definicion.derived:
        return []
    if datos_panel is None:
        try:
            datos_panel = panels.cargar(
                workspace, f"catalogo_{fuente}"
            )
        except Exception:
            current_app.logger.exception(
                "No se pudo leer la clasificación de solución para %s",
                fuente,
            )
            return []
    datos = datos_panel
    ya_en_fase = {
        str(fila.get("fila_catalogo"))
        for fila in filas_fase
        if fila.get("fila_catalogo") not in (None, "")
    }
    eventos = {
        str(evento.get("raw_index")): evento
        for evento in canonical.leer_canonico(workspace, fuente)
    }
    indice = indicios.indice_cruces_eventquery(workspace, fuente)
    candidatos = []
    for evento_panel in datos.get("eventos", []):
        origen = evento_panel.get("origen") or {}
        if origen.get("tabla") != "catalogos" or origen.get("opcion") != fuente:
            continue
        if not evento_panel.get("sospechoso"):
            continue
        fila_catalogo = origen.get("fila")
        if fila_catalogo is None or str(fila_catalogo) in ya_en_fase:
            continue
        evento = eventos.get(str(fila_catalogo))
        if not evento:
            continue
        con_cruce = indicios.estado_cruce_eventquery(
            workspace, fuente, evento, indice=indice
        )
        if con_cruce is not True:
            continue
        candidatos.append((evento_panel, evento, fila_catalogo, con_cruce))
    if not candidatos:
        return []

    event_ids = {
        str(evento.get("event_id") or "") for _panel, evento, *_ in candidatos
    }
    arribos = _registros_por_evento(
        canonical.leer_arribos_eventos(workspace, fuente, event_ids)
    )
    sin_arribos = _registros_por_evento(
        canonical.leer_estaciones_sin_arribos_eventos(
            workspace, fuente, event_ids
        )
    )
    filas = []
    for evento_panel, evento, fila_catalogo, con_cruce in candidatos:
        event_id = str(evento.get("event_id") or "")
        evaluacion = indicios.evaluar_evento(
            evento,
            arribos.get(event_id, []),
            sin_arribos.get(event_id, []),
            source_id=fuente,
            con_cruce=True,
            sospechoso=True,
            perfil_disponible=bool(evento_panel.get("perfil")),
        )
        filas.append(
            _fila_sospechosa(
                evento,
                fuente,
                fila_catalogo,
                con_cruce,
                evaluacion=evaluacion,
            )
        )
    return filas


def _filtros() -> dict[str, str]:
    """Filtros activos, incluidos rangos compactos y la compatibilidad min/max."""
    textos: dict[str, str] = {}
    rangos: dict[str, dict[str, str]] = {}
    for clave, valor in request.args.items():
        if not clave.startswith("f_"):
            continue
        limpio = valor.strip()
        if not limpio:
            continue
        nombre = clave[2:]
        if nombre.endswith("_min"):
            rangos.setdefault(nombre[:-4], {})["min"] = limpio
        elif nombre.endswith("_max"):
            rangos.setdefault(nombre[:-4], {})["max"] = limpio
        else:
            textos[nombre] = limpio
    for columna, rango in rangos.items():
        minimo = rango.get("min", "").strip()
        maximo = rango.get("max", "").strip()
        if minimo and maximo:
            textos[columna] = f"{minimo}..{maximo}"
        elif minimo:
            textos[columna] = (
                minimo
                if minimo.startswith((">=", "<=", ">", "<", "="))
                else f">={minimo}"
            )
        elif maximo:
            textos[columna] = (
                maximo
                if maximo.startswith((">=", "<=", ">", "<", "="))
                else f"<={maximo}"
            )
    return textos


def _rangos_de_filtros(filtros: dict[str, str]) -> dict[str, dict[str, str]]:
    """Separa los filtros combinados en mínimo y máximo para la plantilla."""
    rangos: dict[str, dict[str, str]] = {}
    for clave, patron in filtros.items():
        if ".." in patron:
            minimo, maximo = patron.split("..", 1)
            rangos[clave] = {"min": minimo.strip(), "max": maximo.strip()}
        elif patron.startswith(">="):
            rangos[clave] = {"min": patron[2:].strip(), "max": ""}
        elif patron.startswith("<="):
            rangos[clave] = {"min": "", "max": patron[2:].strip()}
        elif patron.startswith(">"):
            rangos[clave] = {"min": patron, "max": ""}
        elif patron.startswith("<"):
            rangos[clave] = {"min": "", "max": patron}
        elif patron.startswith("="):
            valor = patron[1:].strip()
            rangos[clave] = {"min": valor, "max": valor}
        else:
            rangos[clave] = {"min": patron, "max": patron}
    return rangos


def _opcion_valida(tabla: str, job: Job) -> tuple[dict, list[tuple[str, str]], str]:
    if tabla not in TABLAS:
        abort(404)
    config = TABLAS[tabla]
    opciones = _opciones(tabla, job)
    if not opciones:
        abort(404)
    claves = [clave for clave, _titulo in opciones]
    parametro = PARAMETROS[tabla]
    opcion = request.args.get(parametro) or (
        request.args.get("clave") or request.args.get("fuente") or claves[0]
    )
    if opcion not in claves:
        abort(404)
    return config, opciones, opcion


def titulo_columna(clave: str) -> str:
    if clave in TITULOS:
        return TITULOS[clave]
    if clave.startswith("analista_"):
        codigo = clave[len("analista_") :]
        etiqueta = fuentes_manifest.etiqueta(codigo)
        if etiqueta != codigo:
            return f"Analista probable ({etiqueta})"
    return clave.replace("_", " ").strip().capitalize()


@results_bp.get("/jobs/<job_id>/resultados")
@login_required
@permiso_requerido("resultados.ver")
def overview(job_id: str):
    job = _job(job_id)
    return redirect(url_for("jobs.detalle", job_id=job.id) + "#resultados")


def _distancias_picks(detalle) -> dict[str, float]:
    """Distancias por estación a partir del detalle de cobertura."""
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


def _combinar_picks(filas: list[dict], workspace, fuente: str) -> None:
    """Agrega a la revisión las estaciones cercanas que no aportaron."""
    if not fuente:
        return
    picks = picks_coverage.leer_crudo(workspace, fuente)
    if not picks:
        return
    seleccion = []
    event_ids = set()
    eventos_analizados = set()
    for pick in picks:
        event_id = str(pick.get("evento") or "")
        if not event_id:
            continue
        sin_picar = int(pick.get("sin_picar_n") or 0)
        no_usadas = int(pick.get("no_usadas_n") or 0)
        if sin_picar + no_usadas <= 0:
            continue
        event_ids.add(event_id)
        if str(pick.get("senal_estado") or "") == "analizado":
            eventos_analizados.add(event_id)
        seleccion.append((pick, event_id))
    resultados = picks_signal.resultados_por_evento(fuente, event_ids)
    try:
        distancias_canonicas = picks_signal.distancias_canonicas(
            workspace,
            fuente,
            event_ids=eventos_analizados | set(resultados),
        )
    except Exception:  # noqa: BLE001 - la distancia es opcional
        distancias_canonicas = {}
    por_evento = {
        str(fila.get("evento") or ""): fila for fila in filas
    }
    for pick, event_id in seleccion:
        sin_picar = int(pick.get("sin_picar_n") or 0)
        no_usadas = int(pick.get("no_usadas_n") or 0)
        total = sin_picar + no_usadas
        prioridad = str(pick.get("prioridad") or "Informativa")
        orden = indicios.ORDEN_PRIORIDAD.get(prioridad, 1)
        estado_senal = str(pick.get("senal_estado") or "pendiente")
        resultado_senal = None
        decodificada = None
        if event_id in resultados:
            decodificada = picks_coverage.decodificar_fila(pick)
            huella = picks_signal.huella_fila(decodificada)
            for candidato in resultados[event_id]:
                if candidato.fingerprint == huella:
                    resultado_senal = candidato
                    break
            if resultado_senal is not None:
                pick = decodificada
        con_detalle = estado_senal == "analizado" or resultado_senal is not None
        if con_detalle and decodificada is None:
            decodificada = picks_coverage.decodificar_fila(pick)
            pick = decodificada
        detalle_pick = (pick.get("detalle") or []) if con_detalle else []
        campos = {
            "picks_sin_picar": sin_picar,
            "picks_no_usadas": no_usadas,
            "picks_fases_no_usadas": int(
                pick.get("fases_no_usadas_n") or 0
            ),
            "picks_total": total,
            "picks_min_distancia": pick.get("min_distancia_km") or "",
            "picks_prioridad": prioridad,
            "picks_orden": orden,
            "picks_estaciones": pick.get("estaciones") or "",
            "picks_detalle": detalle_pick,
            "picks_distancias": (
                _distancias_picks(detalle_pick) if con_detalle else {}
            ),
            "picks_senal_n": int(pick.get("senal_n") or 0),
            "picks_senal_estaciones": pick.get("senal_estaciones") or "",
            "picks_senal_detalle": {},
            "picks_senal_debiles_n": 0,
            "picks_senal_solo_p_n": 0,
            "picks_senal_solo_s_n": 0,
            "picks_senal_estado": estado_senal,
            "picks_n_usadas": int(pick.get("n_usadas") or 0),
        }
        distancias = (
            dict(distancias_canonicas.get(event_id) or {})
            if con_detalle
            else {}
        )
        distancias.update(campos.get("picks_distancias") or {})
        detalle_ui: dict = {}
        if resultado_senal is not None:
            detalle_ui = picks_signal.detalle_ui(
                resultado_senal.detalle
            )
            distancias.update(detalle_ui.get("distancias") or {})
            campos.update(
                {
                    "picks_senal_n": int(resultado_senal.senal_n or 0),
                    "picks_senal_estaciones": (
                        resultado_senal.senal_estaciones or ""
                    ),
                    "picks_senal_debiles_n": len(
                        detalle_ui.get("debiles") or {}
                    ),
                    "picks_senal_solo_p_n": len(
                        detalle_ui.get("solo_p") or {}
                    ),
                    "picks_senal_solo_s_n": len(
                        detalle_ui.get("solo_s") or {}
                    ),
                    "picks_senal_estado": (
                        resultado_senal.estado or "pendiente"
                    ),
                }
            )
        campos["picks_distancias"] = distancias
        detalle_ui["distancias"] = distancias
        campos["picks_senal_detalle"] = detalle_ui
        fila = por_evento.get(event_id)
        if fila is None:
            n_usadas = campos["picks_n_usadas"]
            fila = {
                "fuente": fuente,
                "evento": event_id,
                "id_evento_fuente": pick.get("id_evento_fuente") or "",
                "fecha_hora": pick.get("fecha_hora") or "",
                "latitud": pick.get("latitud") or "",
                "longitud": pick.get("longitud") or "",
                "profundidad_km": pick.get("profundidad_km") or "",
                "magnitud": pick.get("magnitud") or "",
                "analista": pick.get("analista") or "",
                "region": "",
                "fila_catalogo": pick.get("fila_catalogo") or "",
                "cruce_eventquery": "",
                "anomalia": "No",
                "fuerza": "",
                "prioridad": prioridad,
                "prioridad_orden": orden,
                "patron": "",
                "contexto": "",
                "extremo": "No",
                "n_disponibles": n_usadas + total,
                "inventario_disponible": "Sí",
                "n_usadas": n_usadas,
                "azimutal_gap": "",
                "max_residual_usado": "",
                "residual_mediana": "",
                "n_outliers": "",
                "n_fuera_de_orden": "",
                "n_fuera_de_orden_debiles": "",
                "n_picks_antes_origen": "",
                "tipos_indicio": "picks_faltantes",
                "resumen": "Estaciones cercanas sin aportar",
                "residual_temporal": "No",
                "residual_fuentes": "",
                "sospechoso": "Desconocido",
                "explicacion_sospechoso": "",
                "wadati_n": "",
                "wadati_vp_vs": "",
                "wadati_r2": "",
                "wadati_dispersion": "",
                "wadati_calidad": "",
                "motivo": "picks",
            }
            filas.append(fila)
            por_evento[event_id] = fila
        else:
            fila["motivo"] = "ambas"
            tipos = [
                tipo.strip()
                for tipo in str(fila.get("tipos_indicio") or "").split(",")
                if tipo.strip()
            ]
            if "picks_faltantes" not in tipos:
                tipos.append("picks_faltantes")
            fila["tipos_indicio"] = ", ".join(tipos)
        fila.update(campos)


ORDENES_REVISION = {
    "recomendado": "Recomendado",
    "fecha": "Fecha",
    "sin_aportar": "Estaciones sin aportar",
    "distancia": "Distancia mínima",
    "cobertura": "Cobertura",
}

AYUDAS_ORDEN = {
    "recomendado": (
        "Urgencia → cobertura → estaciones sin aportar → proporción → "
        "distancia → fecha. Las soluciones de un mismo evento publicado "
        "quedan juntas, con la preferente primero."
    ),
    "fecha": "Primero los eventos más recientes.",
    "sin_aportar": "Primero los eventos con más estaciones sin aportar.",
    "distancia": "Primero la estación sin aportar más cercana.",
    "cobertura": "Primero cobertura fuerte y luego más estaciones sin aportar.",
}

FILTROS_SENAL = {
    "": "Todas",
    "pendiente": "Pendientes",
    "con_senal": "Con señal",
    "solo_p": "Solo P",
    "solo_s": "Solo S",
    "sin_senal": "Sin señal clara",
    "sin_datos": "Sin datos",
}


def _texto_busqueda(valor) -> str:
    return " ".join(str(valor or "").lower().split())


def _coincide_busqueda(fila: dict, consulta: str) -> bool:
    if not consulta:
        return True
    texto = " ".join(
        str(fila.get(clave) or "")
        for clave in (
            "evento",
            "id_evento_fuente",
            "fecha_hora",
            "region",
            "analista",
            "magnitud",
        )
    )
    return _texto_busqueda(consulta) in _texto_busqueda(texto)


def _coincide_senal(fila: dict, filtro: str) -> bool:
    estado = fila.get("picks_senal_estado") or "pendiente"
    if filtro == "pendiente":
        return bool(fila.get("picks_total")) and (
            estado not in picks_signal.ESTADOS_TERMINALES
        )
    if filtro == "con_senal":
        return estado == "analizado" and int(
            fila.get("picks_senal_n") or 0
        ) > 0
    if filtro == "solo_p":
        return estado == "analizado" and int(
            fila.get("picks_senal_solo_p_n") or 0
        ) > 0
    if filtro == "solo_s":
        return estado == "analizado" and int(
            fila.get("picks_senal_solo_s_n") or 0
        ) > 0
    if filtro == "sin_senal":
        return (
            estado == "analizado"
            and int(fila.get("picks_senal_n") or 0) == 0
            and int(fila.get("picks_senal_solo_p_n") or 0) == 0
            and int(fila.get("picks_senal_solo_s_n") or 0) == 0
            and int(fila.get("picks_senal_debiles_n") or 0) == 0
        )
    if filtro == "sin_datos":
        return estado in ("sin_datos", "sin_candidatas")
    return True


def _nivel_revision(fila: dict) -> int:
    """Nivel del orden recomendado: 0 es lo más urgente."""
    if fila.get("solo_picks"):
        return 4
    con_cruce = fila.get("cruce_eventquery") == "con_cruce"
    sospechoso = fila.get("sospechoso") == "Sí"
    prioridad = fila.get("prioridad_base") or "Sin evaluar"
    if con_cruce and sospechoso and prioridad == "Alta":
        return 0
    if con_cruce and (sospechoso or prioridad == "Media"):
        return 1
    if sospechoso and prioridad in ("Alta", "Media"):
        return 2
    if prioridad in ("Alta", "Media"):
        return 3
    return 4


def _distancia_orden(fila: dict) -> float:
    valor = _orden_numerico(fila.get("picks_min_distancia"))
    return valor if valor > 0 else 99999.0


def _clave_orden_recomendado(fila: dict) -> tuple:
    return (
        _nivel_revision(fila),
        -int(fila.get("cobertura_fuerte") or 0),
        -int(fila.get("picks_total") or 0),
        -float(fila.get("ratio_sin_aportar") or 0.0),
        _distancia_orden(fila),
        -fila.get("_fecha_orden", 0),
        str(fila.get("evento") or ""),
    )


def _clave_grupo_recomendado(fila: dict) -> tuple | None:
    """Clave de agrupamiento para soluciones del mismo evento publicado."""
    preferencia = fila.get("cruce_preferencia") or {}
    if not preferencia.get("multiple"):
        return None
    referencia = str(preferencia.get("referencia") or "").strip()
    if not referencia:
        return None
    return ("referencia", referencia)


def _ordenar_revision(filas: list[dict], orden: str) -> None:
    def clave(fila: dict) -> tuple:
        if orden == "fecha":
            return (-fila.get("_fecha_orden", 0),)
        if orden == "sin_aportar":
            return (
                -int(fila.get("picks_total") or 0),
                -float(fila.get("ratio_sin_aportar") or 0.0),
                -fila.get("_fecha_orden", 0),
            )
        if orden == "distancia":
            return (
                _distancia_orden(fila),
                -int(fila.get("picks_total") or 0),
                -fila.get("_fecha_orden", 0),
            )
        if orden == "cobertura":
            return (
                -int(fila.get("cobertura_fuerte") or 0),
                -int(fila.get("picks_total") or 0),
                -fila.get("_fecha_orden", 0),
            )
        return _clave_orden_recomendado(fila)

    if orden != "recomendado":
        filas.sort(key=clave)
        return

    grupos: dict[tuple, list[dict]] = {}
    for indice, fila in enumerate(filas):
        grupo = _clave_grupo_recomendado(fila)
        if grupo is None:
            grupo = ("fila", indice)
        grupos.setdefault(grupo, []).append(fila)

    def clave_interna(fila: dict) -> tuple:
        preferente = fila.get("cruce_preferente")
        orden_preferente = 0 if preferente is True else 1
        return (orden_preferente, _clave_orden_recomendado(fila))

    def clave_grupo(integrantes: list[dict]) -> tuple:
        return min(
            _clave_orden_recomendado(fila) for fila in integrantes
        )

    bloques = sorted(grupos.values(), key=clave_grupo)
    salida: list[dict] = []
    for numero, bloque in enumerate(bloques):
        bloque.sort(key=clave_interna)
        for fila in bloque:
            fila["_grupo_orden"] = numero
            salida.append(fila)
    filas[:] = salida


def _paginas_revision_agrupadas(
    filas: list[dict], por_pagina: int
) -> list[list[dict]]:
    """Divide páginas sin partir un grupo contiguo de soluciones."""
    if not filas:
        return []
    bloques: list[list[dict]] = []
    actual: list[dict] = []
    grupo_actual = None
    for fila in filas:
        grupo = fila.get("_grupo_orden")
        if actual and grupo != grupo_actual:
            bloques.append(actual)
            actual = []
        if not actual:
            grupo_actual = grupo
        actual.append(fila)
    if actual:
        bloques.append(actual)
    paginas: list[list[dict]] = []
    pagina_actual: list[dict] = []
    for bloque in bloques:
        if (
            pagina_actual
            and len(pagina_actual) + len(bloque) > por_pagina
        ):
            paginas.append(pagina_actual)
            pagina_actual = []
        pagina_actual.extend(bloque)
    if pagina_actual:
        paginas.append(pagina_actual)
    return paginas


SORT_REVISION = {
    "fecha": "fecha",
    "evento": "evento",
    "magnitud": "magnitud",
    "mina": "mina",
    "cruce_eventquery": "cruce",
    "solucion": "solucion",
    "prioridad": "prioridad",
    "disponibles": "disponibles",
    "usadas": "usadas",
    "picks": "picks",
    "residual": "residual",
    "patron": "patron",
    "contexto": "contexto",
    "wadati": "wadati",
    "analista": "analista",
    "revision": "revision",
    "indicios": "indicios",
}


def _valor_sort_revision(fila: dict, clave: str):
    """Valor comparable para el ordenamiento de columnas de Revisión."""
    if clave == "fecha":
        return fila.get("_fecha_orden", 0)
    if clave == "evento":
        return str(
            fila.get("id_evento_fuente") or fila.get("evento") or ""
        ).lower()
    if clave == "magnitud":
        return _orden_numerico(fila.get("magnitud"))
    if clave == "mina":
        mina = fila.get("mina") or {}
        return _orden_numerico(mina.get("distancia_km"))
    if clave == "cruce":
        return {
            "con_cruce": 2,
            "sin_cruce": 1,
        }.get(str(fila.get("cruce_eventquery") or ""), 0)
    if clave == "solucion":
        return {"Sí": 2, "No": 1}.get(fila.get("sospechoso"), 0)
    if clave == "prioridad":
        return int(fila.get("prioridad_orden") or 0)
    if clave == "disponibles":
        return _orden_numerico(fila.get("n_disponibles"))
    if clave == "usadas":
        return _orden_numerico(fila.get("n_usadas"))
    if clave == "picks":
        return int(fila.get("picks_total") or 0)
    if clave == "residual":
        return _orden_numerico(fila.get("max_residual_usado"))
    if clave == "patron":
        return str(fila.get("patron") or "").lower()
    if clave == "contexto":
        return 1 if fila.get("contexto") == "fuerte" else 0
    if clave == "wadati":
        return int(fila.get("wadati_orden") or 0)
    if clave == "analista":
        return str(fila.get("analista") or "").lower()
    if clave == "revision":
        info = fila.get("solicitud_info") or {}
        return str(info.get("estado") or "")
    if clave == "indicios":
        if fila.get("motivo") == "sospechosa" or fila.get(
            "tipos_indicio"
        ) == "solución_sospechosa":
            return "sin inconsistencia de fases"
        return str(fila.get("tipos_indicio") or "").lower()
    return ""


def _ordenar_revision_columna(
    filas: list[dict], sort: str, direccion: str
) -> None:
    clave = SORT_REVISION.get(sort)
    if not clave:
        return
    filas.sort(
        key=lambda fila: _valor_sort_revision(fila, clave),
        reverse=direccion == "desc",
    )


CAMPOS_CALIDAD_FASE = (
    "patron",
    "contexto",
    "extremo",
    "fuerza",
    "azimutal_gap",
    "max_residual_usado",
    "residual_mediana",
    "n_outliers",
    "n_fuera_de_orden",
    "n_fuera_de_orden_debiles",
    "n_picks_antes_origen",
    "residual_temporal",
    "residual_fuentes",
    "explicacion_sospechoso",
    "wadati_n",
    "wadati_vp_vs",
    "wadati_r2",
    "wadati_dispersion",
    "wadati_calidad",
)


def _indice_calidad(workspace, fuente: str) -> dict[str, dict]:
    """Calidad de todos los eventos evaluados, indexada por evento."""
    if not fuente:
        return {}
    indice: dict[str, dict] = {}
    for fila in indicios.leer_calidad(workspace, fuente):
        evento = str(fila.get("evento") or "").strip()
        if evento:
            indice[evento] = fila
    return indice


def _fusionar_calidad(fila: dict, calidad: dict | None) -> bool:
    """Completa una fila de revisión con la evaluación de fases disponible."""
    if not calidad:
        return False
    for campo in (
        "n_disponibles",
        "inventario_disponible",
        "n_usadas",
    ):
        valor = calidad.get(campo)
        if valor in (None, ""):
            continue
        actual = fila.get(campo)
        if actual in (None, "") or fila.get("motivo") == "picks":
            fila[campo] = valor
    for campo in CAMPOS_CALIDAD_FASE:
        valor = calidad.get(campo)
        if valor not in (None, "") and fila.get(campo) in (None, ""):
            fila[campo] = valor
    if calidad.get("cruce_eventquery") and not fila.get("cruce_eventquery"):
        fila["cruce_eventquery"] = calidad["cruce_eventquery"]
    if calidad.get("tipos_indicio") and not fila.get("tipos_indicio"):
        fila["tipos_indicio"] = calidad["tipos_indicio"]
    if calidad.get("resumen") and not fila.get("resumen"):
        fila["resumen"] = calidad["resumen"]
    if calidad.get("fila_catalogo") and fila.get("fila_catalogo") in (
        None,
        "",
    ):
        fila["fila_catalogo"] = calidad["fila_catalogo"]
    try:
        n_usadas = int(float(calidad.get("n_usadas") or 0))
    except (TypeError, ValueError):
        n_usadas = 0
    fila["_calidad_fase"] = n_usadas > 0
    return True


def _aplicar_clasificacion(
    fila: dict,
    workspace,
    fuente: str,
    clasificaciones: dict[str, dict],
) -> None:
    clasificacion = clasificaciones.get(str(fila.get("fila_catalogo")))
    if clasificacion is None and not clasificaciones:
        clasificacion = _clasificacion_sospechoso(
            workspace, fuente, fila.get("fila_catalogo")
        )
    if clasificacion:
        fila["sospechoso"] = (
            "Sí" if clasificacion.get("sospechoso") else "No"
        )
        fila["sospechoso_residuo_km"] = clasificacion.get("residuo_km")
        fila["sospechoso_perp_km"] = clasificacion.get("perp_km")


def _filas_revision(workspace, fuente, usuario) -> list[dict]:
    """Filas de revisión: fase, solución, prioridad y visibilidad."""
    filas = indicios.leer_indicios(workspace, fuente) if fuente else []
    datos_panel = _panel_catalogo(workspace, fuente)
    clasificaciones = {
        str((evento.get("origen") or {}).get("fila")): evento
        for evento in (datos_panel.get("eventos") or [])
        if (evento.get("origen") or {}).get("tabla") == "catalogos"
    }
    for fila in filas:
        _aplicar_clasificacion(fila, workspace, fuente, clasificaciones)
        fila["motivo"] = "ambas" if fila.get("sospechoso") == "Sí" else "fase"

    filas.extend(
        _filas_sospechosas_sin_fase(
            workspace, fuente, filas, datos_panel=datos_panel
        )
    )
    _combinar_picks(filas, workspace, fuente)

    # Soluciones alternativas de SeisComp. Si el evento ya está en la lista
    # por fases o picks, se enriquece la misma fila para no duplicarlo.
    comparaciones_origenes = origins.leer(workspace, fuente)
    if comparaciones_origenes:
        eventos_origenes = canonical.leer_canonico(workspace, fuente)
        candidates = origins.filas_para_revision(
            comparaciones_origenes, eventos_origenes, incluir_todas=True
        )
        eventos_por_id = {
            str(evento.get("event_id") or ""): evento
            for evento in eventos_origenes
        }
        indice_cruces = indicios.indice_cruces_eventquery(workspace, fuente)
        for candidate in candidates:
            evento = eventos_por_id.get(str(candidate.get("evento") or ""))
            if evento is None:
                continue
            try:
                cruce = indicios.estado_cruce_eventquery(
                    workspace, fuente, evento, indice=indice_cruces
                )
            except Exception:  # noqa: BLE001 - el cruce es opcional
                cruce = None
            candidate["cruce_eventquery"] = (
                "con_cruce"
                if cruce is True
                else "sin_cruce"
                if cruce is False
                else ""
            )
            clasificacion = clasificaciones.get(
                str(evento.get("raw_index"))
            )
            if clasificacion is None and not clasificaciones:
                clasificacion = _clasificacion_sospechoso(
                    workspace, fuente, evento.get("raw_index")
                )
            if clasificacion:
                candidate["sospechoso"] = (
                    "Sí" if clasificacion.get("sospechoso") else "No"
                )
                candidate["sospechoso_residuo_km"] = clasificacion.get(
                    "residuo_km"
                )
                candidate["sospechoso_perp_km"] = clasificacion.get(
                    "perp_km"
                )
            else:
                candidate["sospechoso"] = ""
        existentes = {
            str(fila.get("evento") or ""): fila for fila in filas
        }
        for candidate in candidates:
            fila = existentes.get(candidate["evento"])
            es_mejor = bool(
                (candidate.get("origen_alternativo") or {}).get(
                    "tiene_alternativa_mejor"
                )
            )
            if fila is None:
                if not es_mejor:
                    continue
                filas.append(candidate)
                existentes[candidate["evento"]] = candidate
                continue
            fila["origen_alternativo"] = candidate["origen_alternativo"]
            fila["delta_fases"] = candidate.get("delta_fases", 0)
            fila["delta_estaciones"] = candidate.get("delta_estaciones", 0)
            fila["n_origenes"] = candidate.get("n_origenes", 0)
            fila["n_alternativas"] = candidate.get("n_alternativas", 0)
            fila["texto_origen_alternativo"] = candidate.get("texto_motivo")
            if candidate.get("cruce_eventquery") and (
                es_mejor or not fila.get("cruce_eventquery")
            ):
                fila["cruce_eventquery"] = candidate["cruce_eventquery"]
            if candidate.get("sospechoso") and (
                es_mejor
                or fila.get("sospechoso") in (None, "", "Desconocido")
            ):
                fila["sospechoso"] = candidate["sospechoso"]
                fila["sospechoso_residuo_km"] = candidate.get(
                    "sospechoso_residuo_km"
                )
                fila["sospechoso_perp_km"] = candidate.get(
                    "sospechoso_perp_km"
                )

    calidad_por_evento = _indice_calidad(workspace, fuente)
    for fila in filas:
        _fusionar_calidad(
            fila,
            calidad_por_evento.get(str(fila.get("evento") or "")),
        )
        _aplicar_clasificacion(fila, workspace, fuente, clasificaciones)

    for fila in filas:
        comparacion = comparaciones_origenes.get(
            str(fila.get("evento") or "")
        )
        if fila.get("origen_alternativo"):
            fila["estado_origenes"] = "con_alternativas"
        elif comparacion and not comparacion.get("n_alternativas"):
            fila["estado_origenes"] = "solo_preferida"
        else:
            fila["estado_origenes"] = "sin_datos"

    indice_preferencias = indicios.indice_preferencias_cruce(workspace)
    for fila in filas:
        con_cruce_fila = _estado_cruce_desde_texto(
            fila.get("cruce_eventquery")
        )
        preferencia = (
            indicios.preferencia_para_fila(
                workspace, fuente, fila, indice=indice_preferencias
            )
            if con_cruce_fila is True
            else None
        )
        fila["cruce_preferencia"] = preferencia
        fila["cruce_preferente"] = (
            bool(preferencia["preferente"])
            if preferencia is not None
            else True if con_cruce_fila is True else None
        )
        fila["cruce_no_preferente"] = bool(
            preferencia is not None and not preferencia["preferente"]
        )

    for fila in filas:
        if fila.get("motivo") == origins.MOTIVO:
            fila["solo_picks"] = False
            fila["prioridad_base"] = fila.get("prioridad") or "Informativa"
            fila["prioridad_orden"] = indicios.ORDEN_PRIORIDAD[
                fila["prioridad_base"]
            ]
            fila["motivo_prioridad"] = origins.TEXTO_MOTIVO
            fila["revision_prioritaria"] = (
                "Sí" if fila["prioridad_base"] == "Media" else "No"
            )
            fila["wadati_orden"] = 0
            fila["cobertura_fuerte"] = 0
            fila["senal_pendiente"] = False
            fila["nivel_revision"] = (
                3 if fila["prioridad_base"] == "Media" else 4
            )
            fila["_sospechoso_orden"] = 0
            fila["_fecha_orden"] = _fecha_orden(fila.get("fecha_hora"))
            fila["ratio_sin_aportar"] = 0.0
            continue
        prioridad_solo_picks = (
            fila.get("motivo") == "picks"
            and not fila.get("origen_alternativo")
        )
        solo_picks = prioridad_solo_picks and not fila.get("_calidad_fase")
        fila["solo_picks"] = solo_picks
        con_cruce = _estado_cruce_desde_texto(
            fila.get("cruce_eventquery")
        )
        sospechoso = _bool_desde_texto(fila.get("sospechoso"))
        prioridad_base = indicios.prioridad_evento(
            indicios.publicado_para_prioridad(
                con_cruce, fila.get("cruce_preferente")
            ),
            fila.get("fuerza") or "",
            sospechoso,
        )
        fila["prioridad_base"] = prioridad_base
        orden_base = indicios.ORDEN_PRIORIDAD[prioridad_base]
        picks_orden = int(fila.get("picks_orden") or 0)
        if picks_orden > orden_base:
            prioridad = fila.get("picks_prioridad") or "Informativa"
            fila["prioridad_orden"] = picks_orden
            fila["motivo_prioridad"] = (
                "Solo cobertura de picks"
                if prioridad_solo_picks
                else "Cobertura de picks"
            )
        else:
            prioridad = prioridad_base
            fila["prioridad_orden"] = orden_base
            if prioridad == "Alta":
                fila["motivo_prioridad"] = (
                    "Localización + fases"
                    if fila.get("fuerza") == "fuerte"
                    else "Localización"
                )
            elif prioridad == "Media":
                fila["motivo_prioridad"] = "Fases"
            elif prioridad == "Baja":
                fila["motivo_prioridad"] = "No publicado"
            else:
                fila["motivo_prioridad"] = ""
        origen_alt = fila.get("origen_alternativo") or {}
        origen_prioridad = origen_alt.get("prioridad") or ""
        if (
            origen_prioridad
            and indicios.ORDEN_PRIORIDAD.get(origen_prioridad, 0)
            > indicios.ORDEN_PRIORIDAD.get(prioridad, 0)
        ):
            prioridad = origen_prioridad
            fila["prioridad_orden"] = indicios.ORDEN_PRIORIDAD[
                origen_prioridad
            ]
            fila["motivo_prioridad"] = origins.TEXTO_MOTIVO
        fila["prioridad"] = prioridad
        fila["wadati_orden"] = {
            "consistente": 1,
            "preliminar": 2,
            "dudoso": 3,
            "insuficiente": 0,
        }.get(str(fila.get("wadati_calidad") or "").lower(), 0)
        fila["revision_prioritaria"] = (
            "Sí"
            if prioridad in ("Alta", "Media") and not prioridad_solo_picks
            else "No"
        )
        total_picks = int(fila.get("picks_total") or 0)
        disponibles = int(fila.get("n_disponibles") or 0)
        fila["ratio_sin_aportar"] = (
            total_picks / disponibles if disponibles > 0 else 0.0
        )
        n_usadas = int(fila.get("n_usadas") or 0)
        fila["cobertura_fuerte"] = (
            1
            if str(fila.get("contexto") or "").lower() == "fuerte"
            or (not fila.get("contexto") and n_usadas >= 5)
            else 0
        )
        fila["senal_pendiente"] = bool(total_picks) and (
            fila.get("picks_senal_estado")
            not in picks_signal.ESTADOS_TERMINALES
        )
        fila["nivel_revision"] = _nivel_revision(fila)
        fila["_sospechoso_orden"] = {
            "Sí": 2,
            "No": 1,
        }.get(fila.get("sospechoso"), 0)
        fila["_fecha_orden"] = _fecha_orden(fila.get("fecha_hora"))

    for fila in filas:
        fila["mina"] = mina_cercana(
            fila.get("latitud"),
            fila.get("longitud"),
            fila.get("profundidad_km"),
        )

    filas_sin_cruce = [
        fila
        for fila in filas
        if str(fila.get("cruce_eventquery") or "") == "sin_cruce"
    ]
    if filas_sin_cruce:
        relaciones = indicios.relaciones_sin_cruce_por_evento(workspace)
        for fila in filas_sin_cruce:
            clave = (
                str(fila.get("fuente") or ""),
                str(fila.get("evento") or ""),
            )
            fila["posible_relacion_sin_cruce"] = relaciones.get(clave)

    if usuario_restringido(usuario):
        filas = [fila for fila in filas if evento_visible(fila, usuario)]
    return filas


@results_bp.get("/jobs/<job_id>/indicios")
@login_required
@permiso_requerido("resultados.ver")
def indicios_eventos(job_id: str):
    """Listado de eventos con indicios de anomalías en las fases."""
    job = _job(job_id)
    workspace = ruta_workspace(job.id)
    fuentes = _fuentes_job(job)
    resumen = indicios.asegurar_indicios(workspace, fuentes, job_id=job.id)

    fuente = request.args.get("fuente", "").strip()
    if fuente not in fuentes:
        fuente = fuentes[0] if fuentes else ""
    alcance = request.args.get("alcance", "prioritarios").strip()
    if alcance == "publicados":
        argumentos = request.args.to_dict(flat=True)
        argumentos["alcance"] = "cruce_eventquery"
        return redirect(
            url_for("results.indicios_eventos", job_id=job.id, **argumentos)
        )
    if alcance not in (
        "prioritarios",
        "cruce_eventquery",
        "todos",
        "picks",
        "origenes",
    ):
        alcance = "prioritarios"
    q = request.args.get("q", "").strip()

    puede_crear_revision = tiene_permiso(current_user, "revisiones.crear")
    analistas = review.usuarios_analistas() if puede_crear_revision else []
    analista_sel = request.args.get("analista", "").strip()
    analista_id: int | str | None = None
    analista_fuente = ""
    if analista_sel == "sin":
        analista_id = "sin"
    elif analista_sel.startswith("fuente:"):
        analista_fuente = analista_sel[len("fuente:") :].strip()
    elif analista_sel:
        try:
            analista_id = int(analista_sel)
        except ValueError:
            analista_id = None
    max_eventos = int(
        current_app.config.get("RCS_INFORME_MAX_EVENTOS", 50) or 50
    )
    analista_nombre = next(
        (a.username for a in analistas if a.id == analista_id), ""
    )

    filas = _filas_revision(workspace, fuente, current_user)

    if analistas:
        for fila in filas:
            usuario = usuario_de_fila(fila, analistas)
            fila["analista_usuario_id"] = (
                usuario.id if usuario is not None else None
            )
    analistas_fuente = sorted(
        {
            str(fila.get("analista")).strip()
            for fila in filas
            if str(fila.get("analista") or "").strip()
            and not fila.get("analista_usuario_id")
        }
    )
    if analista_fuente:
        analista_nombre = analista_fuente
        filas = [
            fila
            for fila in filas
            if str(fila.get("analista") or "").strip() == analista_fuente
        ]
    elif analista_id == "sin":
        filas = [
            fila
            for fila in filas
            if fila.get("analista_usuario_id") is None
        ]
    elif analista_id is not None:
        filas = [
            fila
            for fila in filas
            if fila.get("analista_usuario_id") == analista_id
        ]
    if q:
        filas = [fila for fila in filas if _coincide_busqueda(fila, q)]

    origenes_alternativos = sum(
        1
        for fila in filas
        if (fila.get("origen_alternativo") or {}).get(
            "tiene_alternativa_mejor"
        )
    )

    estados_evento = (
        review.estados_eventos(
            job.id,
            [fuente],
            current_user.id,
            incluir_otros_trabajos=True,
        )
        if fuente
        else {}
    )
    solicitudes_evento, solicitudes_fila = (
        review.solicitudes_eventos(
            job.id, [fuente], incluir_otros_trabajos=True
        )
        if fuente
        else ({}, {})
    )
    puede_miniaturas = tiene_permiso(current_user, "catalogos.ver")
    for fila in filas:
        info = estados_evento.get((fuente, fila.get("evento")))
        fila["solicitud_info"] = info
        fila["revision_info"] = info
        lista = solicitudes_evento.get((fuente, fila.get("evento")))
        if lista is None:
            lista = solicitudes_fila.get(
                (fuente, fila.get("fila_catalogo"))
            )
        fila["revision_solicitudes"] = lista or []
        mapa = mapa_fila(fila.get("latitud"), fila.get("longitud"))
        fila["_mapa"] = mapa
        fila["_mapa_color"] = colores.COLOR_NO_PERCIBIDO
        try:
            indice_fila = int(fila.get("fila_catalogo"))
        except (TypeError, ValueError):
            indice_fila = None
        fila["url_miniatura"] = (
            url_for(
                "results.miniatura",
                job_id=job.id,
                tabla="catalogos",
                opcion=fuente,
                fila=indice_fila,
            )
            if puede_miniaturas and fuente and indice_fila is not None
            else ""
        )

    info_fuente = dict((resumen or {}).get("fuentes", {}).get(fuente, {}))
    info_fuente["origenes_alternativos"] = origenes_alternativos
    info_fuente["con_anomalia_fuerte"] = sum(
        1 for fila in filas if fila.get("fuerza") == "fuerte"
    )
    info_fuente["con_anomalia_debil"] = sum(
        1 for fila in filas if fila.get("fuerza") == "débil"
    )
    info_fuente["con_anomalia"] = (
        info_fuente["con_anomalia_fuerte"]
        + info_fuente["con_anomalia_debil"]
    )
    info_fuente["revision_prioritaria"] = sum(
        1 for fila in filas if fila["revision_prioritaria"] == "Sí"
    )
    info_fuente["con_cruce_eventquery"] = sum(
        1 for fila in filas if fila.get("cruce_eventquery") == "con_cruce"
    )
    info_fuente["con_cruce_preferente"] = sum(
        1
        for fila in filas
        if fila.get("cruce_eventquery") == "con_cruce"
        and fila.get("cruce_preferente") is True
    )
    info_fuente["con_cruce_no_preferente"] = sum(
        1
        for fila in filas
        if fila.get("cruce_eventquery") == "con_cruce"
        and fila.get("cruce_no_preferente")
    )
    info_fuente["picks_eventos"] = sum(
        1 for fila in filas if fila.get("picks_total")
    )
    info_fuente["picks_sin_picar"] = sum(
        int(fila.get("picks_sin_picar") or 0) for fila in filas
    )
    info_fuente["picks_no_usadas"] = sum(
        int(fila.get("picks_no_usadas") or 0) for fila in filas
    )
    info_fuente["picks_fases_no_usadas"] = sum(
        int(fila.get("picks_fases_no_usadas") or 0) for fila in filas
    )

    orden = request.args.get("orden", "recomendado").strip()
    if orden not in ORDENES_REVISION:
        orden = "recomendado"
    sort = request.args.get("sort", "").strip()
    if sort not in SORT_REVISION:
        sort = ""
    direccion = request.args.get("dir", "asc").strip()
    if direccion not in ("asc", "desc"):
        direccion = "asc"
    filtro_senal = request.args.get("senal", "").strip()
    if filtro_senal not in FILTROS_SENAL:
        filtro_senal = ""
    cruce_filtro = request.args.get("cruce", "").strip()
    if cruce_filtro not in (
        "",
        "con_cruce",
        "con_cruce_preferente",
        "con_cruce_no_preferente",
        "sin_cruce",
        "sin_evaluar",
    ):
        cruce_filtro = ""

    if alcance == "prioritarios":
        filas = [
            fila for fila in filas if fila["revision_prioritaria"] == "Sí"
        ]
    elif alcance == "cruce_eventquery":
        filas = [
            fila
            for fila in filas
            if fila.get("cruce_eventquery") == "con_cruce"
        ]
    elif alcance == "picks":
        filas = [fila for fila in filas if fila.get("picks_total")]
    elif alcance == "origenes":
        filas = [
            fila
            for fila in filas
            if (fila.get("origen_alternativo") or {}).get(
                "tiene_alternativa_mejor"
            )
        ]

    _ordenar_revision(filas, orden)
    filas_alcance = list(filas)
    senal_pendientes = sum(
        1 for fila in filas_alcance if fila.get("senal_pendiente")
    )
    cola_senal = [
        fila for fila in filas_alcance if fila.get("senal_pendiente")
    ][:50]
    if filtro_senal:
        filas = [
            fila
            for fila in filas
            if _coincide_senal(fila, filtro_senal)
        ]

    def _estado_cruce(fila: dict) -> str:
        valor = str(fila.get("cruce_eventquery") or "").strip()
        if valor in ("con_cruce", "sin_cruce"):
            return valor
        return "sin_evaluar"

    conteos_cruce = {
        "con_cruce": 0,
        "con_cruce_preferente": 0,
        "con_cruce_no_preferente": 0,
        "sin_cruce": 0,
        "sin_evaluar": 0,
    }
    for fila in filas:
        estado = _estado_cruce(fila)
        conteos_cruce[estado] += 1
        if estado == "con_cruce":
            if fila.get("cruce_preferente") is True:
                conteos_cruce["con_cruce_preferente"] += 1
            elif fila.get("cruce_no_preferente"):
                conteos_cruce["con_cruce_no_preferente"] += 1

    def _coincide_cruce(fila: dict) -> bool:
        estado = _estado_cruce(fila)
        if cruce_filtro == "con_cruce_preferente":
            return estado == "con_cruce" and fila.get("cruce_preferente") is True
        if cruce_filtro == "con_cruce_no_preferente":
            return estado == "con_cruce" and bool(
                fila.get("cruce_no_preferente")
            )
        return not cruce_filtro or estado == cruce_filtro

    if cruce_filtro:
        filas = [fila for fila in filas if _coincide_cruce(fila)]
    if sort:
        _ordenar_revision_columna(filas, sort, direccion)
    info_fuente["senal_pendientes"] = senal_pendientes
    info_fuente["senal_con_senal"] = sum(
        1
        for fila in filas_alcance
        if fila.get("picks_senal_estado") == "analizado"
        and int(fila.get("picks_senal_n") or 0) > 0
    )
    info_fuente["senal_solo_p"] = sum(
        1
        for fila in filas_alcance
        if fila.get("picks_senal_estado") == "analizado"
        and int(fila.get("picks_senal_n") or 0) == 0
        and int(fila.get("picks_senal_solo_p_n") or 0) > 0
    )
    info_fuente["senal_solo_s"] = sum(
        1
        for fila in filas_alcance
        if fila.get("picks_senal_estado") == "analizado"
        and int(fila.get("picks_senal_n") or 0) == 0
        and int(fila.get("picks_senal_solo_s_n") or 0) > 0
    )
    info_fuente["senal_sin_senal"] = sum(
        1
        for fila in filas_alcance
        if fila.get("picks_senal_estado") == "analizado"
        and int(fila.get("picks_senal_n") or 0) == 0
        and int(fila.get("picks_senal_solo_p_n") or 0) == 0
        and int(fila.get("picks_senal_solo_s_n") or 0) == 0
        and int(fila.get("picks_senal_debiles_n") or 0) == 0
    )
    info_fuente["senal_sin_datos"] = sum(
        1
        for fila in filas_alcance
        if fila.get("picks_senal_estado") == "sin_datos"
    )
    resumen_senal = picks_signal.leer_resumen(workspace, fuente)
    corrida = picks_signal_runs.corrida_activa(job.id, fuente)
    corrida_actual = (
        picks_signal_runs.estado_corrida(corrida) if corrida else None
    )

    total_filas = len(filas)
    try:
        por_pagina = int(
            current_app.config.get("RCS_REVISION_POR_PAGINA", 100) or 100
        )
    except (TypeError, ValueError):
        por_pagina = 100
    if por_pagina < 1:
        por_pagina = 100
    paginas_agrupadas = (
        _paginas_revision_agrupadas(filas, por_pagina)
        if orden == "recomendado" and not sort
        else None
    )
    paginas = (
        max(1, len(paginas_agrupadas))
        if paginas_agrupadas is not None
        else max(1, (total_filas + por_pagina - 1) // por_pagina)
    )
    try:
        pagina = int(request.args.get("pagina", "1"))
    except (TypeError, ValueError):
        pagina = 1
    pagina = max(1, min(pagina, paginas))
    if paginas_agrupadas is not None:
        filas = (
            paginas_agrupadas[pagina - 1]
            if paginas_agrupadas
            else []
        )
    else:
        inicio_pagina = (pagina - 1) * por_pagina
        filas = filas[inicio_pagina : inicio_pagina + por_pagina]

    def url_pagina(numero: int) -> str:
        argumentos = request.args.to_dict(flat=True)
        argumentos.pop("pagina", None)
        if numero > 1:
            argumentos["pagina"] = str(numero)
        return url_for(
            "results.indicios_eventos",
            job_id=job.id,
            _anchor="revision-listado",
            **argumentos,
        )

    def url_orden_columna(clave: str) -> str:
        argumentos = request.args.to_dict(flat=True)
        argumentos.pop("pagina", None)
        argumentos.pop("orden", None)
        actual = request.args.get("sort", "").strip()
        actual_dir = request.args.get("dir", "asc").strip()
        argumentos["sort"] = clave
        argumentos["dir"] = (
            "desc" if actual == clave and actual_dir != "desc" else "asc"
        )
        return url_for(
            "results.indicios_eventos",
            job_id=job.id,
            _anchor="revision-listado",
            **argumentos,
        )

    def url_cruce(valor: str) -> str:
        argumentos = request.args.to_dict(flat=True)
        argumentos.pop("pagina", None)
        if valor:
            argumentos["cruce"] = valor
        else:
            argumentos.pop("cruce", None)
        return url_for(
            "results.indicios_eventos",
            job_id=job.id,
            _anchor="revision-listado",
            **argumentos,
        )

    volver = request.full_path.rstrip("?")
    archivo_catalogo = _archivo_tabla("catalogos", fuente, job) if fuente else None
    catalogo_disponible = bool(
        archivo_catalogo and (workspace / archivo_catalogo).is_file()
    )
    for fila in filas:
        valor_fila = fila.get("fila_catalogo")
        try:
            indice_fila = (
                int(valor_fila) if valor_fila not in (None, "") else None
            )
        except (TypeError, ValueError):
            indice_fila = None
        ancla = (
            "#soluciones-evento"
            if fila.get("origen_alternativo")
            else "#indicios-fases"
        )
        fila["url_detalle"] = (
            url_for(
                "results.detalle",
                job_id=job.id,
                tabla="catalogos",
                opcion=fuente,
                fila=indice_fila,
                volver=volver,
                volver_etiqueta="Volver a la revisión",
            )
            + ancla
            if catalogo_disponible and indice_fila is not None
            else ""
        )

    etiquetas = {codigo: _alias(job, codigo) for codigo in fuentes}
    etiqueta_referencia = etiqueta_mostrada(
        job, fuentes_manifest.referencia().id
    )
    etiqueta_fuente = etiquetas.get(fuente, fuente)
    return render_template(
        "results/indicios.html",
        job=job,
        resumen=resumen or {},
        fuentes=fuentes,
        etiquetas=etiquetas,
        fuente=fuente,
        etiqueta_referencia=etiqueta_referencia,
        etiqueta_fuente=etiqueta_fuente,
        alcance=alcance,
        filas=filas,
        total_filas=total_filas,
        pagina=pagina,
        paginas=paginas,
        por_pagina=por_pagina,
        url_pagina=url_pagina,
        url_orden_columna=url_orden_columna,
        sort=sort,
        direccion=direccion,
        analistas=analistas,
        analista_id=analista_id,
        analista_fuente=analista_fuente,
        analistas_fuente=analistas_fuente,
        analista_nombre=analista_nombre,
        puede_crear_revision=puede_crear_revision,
        puede_ver_revisiones=tiene_permiso(current_user, "revisiones.ver"),
        max_eventos=max_eventos,
        info_fuente=info_fuente,
        puede_analizar_senal=tiene_permiso(current_user, "trabajos.crear"),
        senal_pendientes=senal_pendientes,
        cola_senal=cola_senal,
        resumen_senal=resumen_senal,
        orden=orden,
        ordenes=ORDENES_REVISION,
        ayuda_orden=AYUDAS_ORDEN.get(orden, ""),
        q=q,
        filtro_senal=filtro_senal,
        filtros_senal=FILTROS_SENAL,
        cruce_filtro=cruce_filtro,
        conteos_cruce=conteos_cruce,
        url_cruce=url_cruce,
        corrida_actual=corrida_actual,
        volver=volver,
    )


@results_bp.get("/jobs/<job_id>/indicios/origenes/<path:evento>/fases")
@login_required
@permiso_requerido("resultados.ver")
def origen_alternativo_fases(job_id: str, evento: str):
    """Fases usadas P/S por estación para comparar origen preferido y alternativas."""
    job = _job(job_id)
    fuente = request.args.get("fuente", "").strip()
    if fuente not in _fuentes_job(job):
        abort(404)
    workspace = ruta_workspace(job.id)
    eventos = canonical.leer_canonico_eventos(
        workspace, fuente, [evento]
    )
    if not eventos:
        abort(404)
    if usuario_restringido(current_user) and not evento_visible(
        eventos[0], current_user
    ):
        abort(404)
    detalle = origins.detalle_fases_origenes(workspace, fuente, evento)
    if detalle is None:
        abort(404)
    return jsonify(detalle)


@results_bp.post("/jobs/<job_id>/indicios/senal")
@login_required
@permiso_requerido("trabajos.crear")
def analizar_senal_picks(job_id: str):
    """Encola el análisis de señal de las candidatas pendientes."""
    job = _job(job_id)
    if request.is_json:
        datos = request.get_json(silent=True) or {}
        eventos = datos.get("eventos") or []
        if isinstance(eventos, str):
            eventos = [eventos]
    else:
        datos = request.form
        eventos = datos.getlist("eventos")
    fuente = str(datos.get("fuente") or "").strip()
    forzar = str(datos.get("forzar") or "").strip().lower() in (
        "1",
        "true",
        "si",
        "sí",
        "yes",
    )
    event_ids = [
        str(evento).strip()
        for evento in eventos
        if str(evento).strip()
    ]
    fuentes = _fuentes_job(job)
    if fuente not in fuentes:
        return jsonify(
            {"estado": "error", "mensaje": "La fuente no pertenece al trabajo."}
        ), 400
    if not fuentes_manifest.permite_senal(fuente):
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "La fuente no tiene formas de onda propias para "
                    "analizar la señal."
                ),
            }
        ), 400
    if not availability.configurada():
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "La correlación de formas de onda no está configurada "
                    "en este entorno."
                ),
            }
        ), 503

    workspace = ruta_workspace(job.id)
    pendientes = [
        fila
        for fila in picks_coverage.leer(workspace, fuente)
        if int(fila.get("total_n") or 0) > 0
        and (
            forzar
            or fila.get("senal_estado")
            not in picks_signal.ESTADOS_TERMINALES
        )
    ]
    if event_ids:
        seleccionados = set(event_ids)
        pendientes = [
            fila
            for fila in pendientes
            if str(fila.get("evento") or "") in seleccionados
        ]
    if not pendientes:
        mensaje = (
            "Los eventos seleccionados no están disponibles para reanalizar."
            if forzar and event_ids
            else "Los eventos seleccionados ya no están pendientes."
            if event_ids
            else "No hay eventos con señal pendiente para analizar."
        )
        return jsonify({"estado": "error", "mensaje": mensaje}), 400

    max_eventos = picks_signal.MAX_EVENTOS
    radio_km = float(job.station_radius_km or 400)
    try:
        tarea = analizar_senal_picks_task.delay(
            job.id,
            fuente,
            max_eventos=max_eventos,
            event_ids=event_ids or None,
            forzar=forzar,
            radio_km=radio_km,
        )
    except Exception:  # noqa: BLE001 - el usuario necesita un mensaje claro
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "No se pudo encolar el análisis de señal. "
                    "Revise el worker y Redis."
                ),
            }
        ), 503

    registrar(
        "picks.signal",
        entity=job.id,
        meta={
            "fuente": fuente,
            "pendientes": len(pendientes),
            "max_eventos": max_eventos,
            "seleccionados": bool(event_ids),
            "forzar": forzar,
        },
    )
    return jsonify(
        {
            "estado": "encolada",
            "task_id": tarea.id,
            "eventos": min(len(pendientes), max_eventos),
            "seleccionados": bool(event_ids),
            "forzar": forzar,
        }
    ), 202


@results_bp.get("/jobs/<job_id>/indicios/senal/<task_id>")
@login_required
@permiso_requerido("resultados.ver")
def estado_senal_picks(job_id: str, task_id: str):
    """Estado del análisis de señal encolado."""
    _job(job_id)
    resultado = celery.AsyncResult(task_id)
    estado = resultado.state
    datos = {"estado": estado}
    if estado == "PROGRESS":
        info = resultado.info or {}
        datos["fase"] = str(info.get("fase") or "")
        datos["procesados"] = int(info.get("procesados") or 0)
        datos["total"] = int(info.get("total") or 0)
        datos["evento"] = str(info.get("evento") or "")
        datos["paso"] = int(info.get("paso") or 0)
        datos["paso_total"] = int(info.get("paso_total") or 0)
    elif estado == "SUCCESS":
        valor = resultado.result or {}
        if isinstance(valor, dict) and valor.get("estado") == "ok":
            datos.update({"estado": "ok", "resultado": valor})
        else:
            datos.update(
                {
                    "estado": "error",
                    "mensaje": str(
                        valor.get("mensaje")
                        if isinstance(valor, dict)
                        else "El análisis no devolvió un resultado válido."
                    ),
                }
            )
    elif estado == "FAILURE":
        datos.update(
            {
                "estado": "error",
                "mensaje": "El análisis de señal falló en el worker.",
            }
        )
    return jsonify(datos)


@results_bp.post("/jobs/<job_id>/indicios/senal/corrida")
@login_required
@permiso_requerido("trabajos.crear")
def crear_corrida_senal(job_id: str):
    """Crea una corrida persistente para los eventos pendientes."""
    job = _job(job_id)
    if request.is_json:
        datos = request.get_json(silent=True) or {}
        eventos = datos.get("eventos") or []
        if isinstance(eventos, str):
            eventos = [eventos]
    else:
        datos = request.form
        eventos = datos.getlist("eventos")
    fuente = str(datos.get("fuente") or "").strip()
    if fuente not in _fuentes_job(job):
        return jsonify(
            {"estado": "error", "mensaje": "La fuente no pertenece al trabajo."}
        ), 400
    if not availability.configurada():
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "La correlación de formas de onda no está configurada "
                    "en este entorno."
                ),
            }
        ), 503

    orden = str(datos.get("orden") or "recomendado").strip()
    if orden not in ORDENES_REVISION:
        orden = "recomendado"
    modo = str(datos.get("modo") or "pendientes").strip()
    if modo not in ("pendientes", "sin_datos", "todo"):
        modo = "pendientes"
    event_ids = {
        str(evento).strip()
        for evento in eventos
        if str(evento).strip()
    }
    workspace = ruta_workspace(job.id)
    filas = _filas_revision(workspace, fuente, current_user)
    _ordenar_revision(filas, orden)
    incluir_terminales = modo != "pendientes"
    if modo == "sin_datos":
        filas = [
            fila
            for fila in filas
            if str(fila.get("picks_senal_estado") or "") == "sin_datos"
        ]
        alcance = "reanalisis_sin_datos"
    elif modo == "todo":
        filas = [fila for fila in filas if fila.get("picks_total")]
        alcance = "reanalisis_todo"
    else:
        alcance = "seleccionados" if event_ids else "todos"
    run = picks_signal_runs.crear_corrida(
        job.id,
        fuente,
        filas,
        evento_ids=event_ids or None,
        alcance=alcance,
        created_by_id=current_user.id,
        incluir_terminales=incluir_terminales,
    )
    if run is None:
        if modo == "sin_datos":
            mensaje = "No hay eventos sin datos para reanalizar."
        elif modo == "todo":
            mensaje = "No hay eventos con cobertura de picks para reanalizar."
        elif event_ids:
            mensaje = "Los eventos seleccionados ya no están pendientes."
        else:
            mensaje = "No hay eventos pendientes de señal."
        return jsonify({"estado": "error", "mensaje": mensaje}), 400

    try:
        procesar_corrida_senal.delay(run.id)
    except Exception:  # noqa: BLE001 - el usuario necesita un mensaje claro
        run.status = "error"
        run.message = "No se pudo encolar la corrida. Revise el worker y Redis."
        run.finished_at = utcnow()
        db.session.commit()
        return jsonify(
            {"estado": "error", "mensaje": run.message}
        ), 503

    registrar(
        "picks.signal.run",
        entity=job.id,
        meta={
            "fuente": fuente,
            "corrida": run.id,
            "total": run.total,
            "alcance": run.scope,
            "modo": modo,
        },
    )
    return jsonify(
        {
            "estado": "encolada",
            "run_id": run.id,
            "total": run.total,
        }
    ), 202


def _run_del_job(job: Job, run_id: str) -> PicksSignalRun:
    run = db.session.get(PicksSignalRun, run_id)
    if run is None or run.job_id != job.id:
        abort(404)
    return run


@results_bp.get("/jobs/<job_id>/indicios/senal/corrida/<run_id>")
@login_required
@permiso_requerido("resultados.ver")
def estado_corrida_senal(job_id: str, run_id: str):
    """Estado de una corrida persistente de señal."""
    job = _job(job_id)
    run = _run_del_job(job, run_id)
    return jsonify(picks_signal_runs.estado_corrida(run))


@results_bp.post("/jobs/<job_id>/indicios/senal/corrida/<run_id>/pausar")
@login_required
@permiso_requerido("trabajos.crear")
def pausar_corrida_senal(job_id: str, run_id: str):
    job = _job(job_id)
    run = _run_del_job(job, run_id)
    picks_signal_runs.pausar(run.id)
    db.session.refresh(run)
    return jsonify(picks_signal_runs.estado_corrida(run))


@results_bp.post("/jobs/<job_id>/indicios/senal/corrida/<run_id>/reanudar")
@login_required
@permiso_requerido("trabajos.crear")
def reanudar_corrida_senal(job_id: str, run_id: str):
    job = _job(job_id)
    run = _run_del_job(job, run_id)
    picks_signal_runs.reanudar(run.id)
    db.session.refresh(run)
    try:
        procesar_corrida_senal.delay(run.id)
    except Exception:  # noqa: BLE001
        run.status = "paused"
        run.message = "No se pudo reanudar. Revise el worker y Redis."
        db.session.commit()
        return jsonify(
            {"estado": "error", "mensaje": run.message}
        ), 503
    return jsonify(picks_signal_runs.estado_corrida(run))


@results_bp.post("/jobs/<job_id>/indicios/senal/corrida/<run_id>/cancelar")
@login_required
@permiso_requerido("trabajos.crear")
def cancelar_corrida_senal(job_id: str, run_id: str):
    job = _job(job_id)
    run = _run_del_job(job, run_id)
    picks_signal_runs.cancelar(run.id)
    db.session.refresh(run)
    return jsonify(picks_signal_runs.estado_corrida(run))


@results_bp.post("/jobs/<job_id>/indicios/revision")
@login_required
@permiso_requerido("revisiones.crear")
def solicitar_revision(job_id: str):
    """Encola la generación del PDF y la creación de la solicitud."""
    job = _job(job_id)
    workspace = ruta_workspace(job.id)
    fuente = request.form.get("fuente", "").strip()
    formato = request.form.get("formato", "pdf").strip().lower()
    nota = request.form.get("nota", "").strip()
    if fuente not in _fuentes_job(job) or formato not in ("pdf", "docx"):
        return jsonify({"error": "Datos de la solicitud inválidos."}), 400

    try:
        ids = sorted(
            {
                int(valor)
                for valor in request.form.getlist("eventos")
                if str(valor).strip()
            }
        )
    except ValueError:
        return jsonify({"error": "Selección de eventos inválida."}), 400

    max_eventos = int(
        current_app.config.get("RCS_INFORME_MAX_EVENTOS", 50) or 50
    )
    if not ids:
        return jsonify({"error": "Seleccione al menos un evento."}), 400
    if len(ids) > max_eventos:
        return (
            jsonify(
                {
                    "error": (
                        f"Máximo {max_eventos} eventos por solicitud."
                    )
                }
            ),
            400,
        )

    filas = _filas_revision(workspace, fuente, current_user)
    por_fila = {
        int(fila["fila_catalogo"]): fila
        for fila in filas
        if fila.get("fila_catalogo") not in (None, "")
    }
    seleccionadas = [por_fila[indice] for indice in ids if indice in por_fila]
    if len(seleccionadas) != len(ids):
        return (
            jsonify(
                {
                    "error": (
                        "Alguno de los eventos seleccionados ya no está "
                        "en la revisión."
                    )
                }
            ),
            400,
        )

    analistas = review.usuarios_analistas()
    asignados = {
        usuario_de_fila(fila, analistas).id
        if usuario_de_fila(fila, analistas) is not None
        else None
        for fila in seleccionadas
    }
    if len(asignados) != 1 or None in asignados:
        return (
            jsonify(
                {
                    "error": (
                        "Seleccione eventos de un solo analista con "
                        "usuario activo."
                    )
                }
            ),
            400,
        )
    asignado = next(iter(asignados))

    conflictos = review.conflictos(
        job.id,
        fuente,
        [fila["evento"] for fila in seleccionadas],
        incluir_bandeja=True,
        user_id=current_user.id,
    )
    if conflictos:
        detalle = "; ".join(
            f"{conflicto['evento']} → "
            f"{review.texto_conflicto(conflicto)}"
            for conflicto in conflictos
        )
        return (
            jsonify(
                {
                    "error": (
                        "Estos eventos ya están en revisión: " + detalle
                    )
                }
            ),
            409,
        )

    resumenes_ondas = availability.resumen_eventos(
        workspace, fuente, [fila["evento"] for fila in seleccionadas]
    )
    for fila in seleccionadas:
        fila["ondas"] = resumenes_ondas.get(fila["evento"], {})

    if request.form.get("accion", "").strip() == "bandeja":
        try:
            for fila in seleccionadas:
                fila_bandeja = dict(fila)
                fila_bandeja["kind"] = "solucion"
                review_drafts.agregar(
                    job.id,
                    current_user.id,
                    {
                        "fila": fila_bandeja,
                        "nota": nota,
                        "assigned_to_id": asignado,
                        "kind": "solucion",
                    },
                )
        except review_drafts.BandejaError as exc:
            return jsonify({"error": str(exc)}), 503
        registrar(
            "revision.bandeja",
            f"job:{job.id}",
            {
                "fuente": fuente,
                "eventos": ids,
                "asignado": asignado,
            },
        )
        return jsonify(
            {"estado": "bandeja", "total": len(seleccionadas)}
        )

    report_id = uuid4().hex
    estado = {
        "job_id": job.id,
        "user_id": current_user.id,
        "assigned_to_id": asignado,
        "fuente": fuente,
        "formato": formato,
        "nota": nota,
        "notified_at": utcnow().isoformat(),
        "base_url": request.host_url.rstrip("/"),
        "filas": [
            {
                clave: fila.get(clave)
                for clave in (
                    "evento",
                    "id_evento_fuente",
                    "fila_catalogo",
                    "fecha_hora",
                    "magnitud",
                    "analista",
                    "prioridad",
                    "motivo",
                    "fuerza",
                    "patron",
                    "contexto",
                    "n_usadas",
                    "max_residual_usado",
                    "sospechoso",
                    "cruce_eventquery",
                    "sospechoso_residuo_km",
                    "sospechoso_perp_km",
                    "wadati_n",
                    "wadati_vp_vs",
                    "wadati_r2",
                    "wadati_dispersion",
                    "wadati_calidad",
                    "ondas",
                    "origen_alternativo",
                    "delta_fases",
                    "delta_estaciones",
                    "n_origenes",
                    "n_alternativas",
                    "texto_origen_alternativo",
                )
            }
            for fila in seleccionadas
        ],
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
        return (
            jsonify({"error": f"No se pudo encolar la solicitud: {exc}"}),
            503,
        )

    registrar(
        "revision.solicitar",
        f"job:{job.id}",
        {
            "fuente": fuente,
            "eventos": ids,
            "formato": formato,
            "asignado": asignado,
            "report_id": report_id,
            "estado": "borrador",
        },
    )
    return jsonify({"report_id": report_id})


@results_bp.get(
    "/jobs/<job_id>/indicios/revision/<report_id>/estado"
)
@login_required
@permiso_requerido("revisiones.crear")
def estado_solicitud_revision(job_id: str, report_id: str):
    job = _job(job_id)
    estado = review_reports.leer_estado(report_id)
    if (
        not estado
        or estado.get("job_id") != job.id
        or estado.get("user_id") != current_user.id
    ):
        abort(404)
    return jsonify(
        {
            "estado": estado.get("estado", ""),
            "progreso": estado.get("progreso", 0),
            "paso": estado.get("paso", ""),
            "error": estado.get("error", ""),
            "aviso": estado.get("aviso", ""),
            "formato": estado.get("formato", ""),
            "url_solicitud": estado.get("url_solicitud", ""),
        }
    )


def _clave_revision_evento(fecha, lat, lon):
    """Clave estable para cruzar filas de resultados con solicitudes."""
    fecha_limpia = " ".join(str(fecha or "").split())
    if not fecha_limpia:
        return None
    try:
        lat_limpia = f"{float(lat):.3f}"
        lon_limpia = f"{float(lon):.3f}"
    except (TypeError, ValueError):
        lat_limpia = str(lat or "").strip()
        lon_limpia = str(lon or "").strip()
    if not lat_limpia or not lon_limpia:
        return None
    return fecha_limpia, lat_limpia, lon_limpia


def _render_tabla(job_id: str, tabla: str, opcion: str):
    job = _job(job_id)
    config, opciones, opcion = _opcion_valida(tabla, job)
    if request.args.get(PARAMETROS[tabla]):
        # La opción explícita ya fue validada en _opcion_valida.
        opcion = request.args.get(PARAMETROS[tabla])

    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    direccion = request.args.get("dir", "asc")
    if direccion not in ("asc", "desc"):
        direccion = "asc"
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "").strip()
    filtros = _filtros()
    restringido = usuario_restringido(current_user)
    catalogo_restringido = restringido and tabla == "catalogos"
    if catalogo_restringido and not codigos_usuario(current_user):
        abort(403)
    ocultas = campos_analista() if catalogo_restringido else None
    if ocultas:
        filtros = {
            clave: valor
            for clave, valor in filtros.items()
            if clave not in ocultas
        }
        if sort in ocultas:
            sort = ""

    tabla_datos = leer_tabla(
        ruta_workspace(job.id),
        archivo,
        q=q,
        filtros=filtros,
        sort=sort,
        direccion=direccion,
        page=page,
        predicado=(
            (lambda fila: evento_visible(fila, current_user))
            if restringido and not catalogo_restringido
            else None
        ),
        columnas_ocultas_busqueda=ocultas,
    )
    filtros = tabla_datos["filtros"]
    tabla_datos["rangos"] = _rangos_de_filtros(filtros)
    if tabla != "excluidos":
        _anotar_identificadores(
            ruta_workspace(job.id),
            tabla,
            opcion,
            tabla_datos["filas"],
        )
    columnas = [(columna, titulo_columna(columna)) for columna in tabla_datos["columnas"]]
    if catalogo_restringido:
        columnas = [
            (columna, titulo)
            for columna, titulo in columnas
            if columna not in ocultas
        ]
    claves_mapa = claves_frontera(tabla_datos["columnas"])
    if tabla == "excluidos":
        fuente_mapa = ""
    elif tabla == "repetidos":
        fuente_mapa = _fuente_de_repetidos(opcion)
    else:
        fuente_mapa = opcion
    es_referencia = fuente_mapa == "publica" or fuentes_manifest.es_referencia(
        fuente_mapa
    )
    atribuciones_referencia = (
        indicios.atribucion_referencias(ruta_workspace(job.id))
        if tabla == "catalogos" and es_referencia
        else {}
    )
    puede_ver_revisiones = tiene_permiso(current_user, "revisiones.ver")
    revisiones = {}
    revisiones_evento = {}
    solicitudes_por_evento = {}
    solicitudes_por_fila = {}
    if puede_ver_revisiones and fuente_mapa:
        estados = review.estados_eventos(
            job.id,
            [fuente_mapa],
            current_user.id,
            incluir_otros_trabajos=True,
        )
        revisiones_evento = {
            (fuente, evento): info
            for (fuente, evento), info in estados.items()
        }
        for info in estados.values():
            clave = _clave_revision_evento(
                info.get("event_time"),
                info.get("latitude"),
                info.get("longitude"),
            )
            if clave is not None:
                revisiones[clave] = info
        (
            solicitudes_por_evento,
            solicitudes_por_fila,
        ) = review.solicitudes_eventos(
            job.id, [fuente_mapa], incluir_otros_trabajos=True
        )
    for fila in tabla_datos["filas"]:
        fila["_atribucion_publicacion"] = (
            atribuciones_referencia.get(str(fila.get("_fila")))
            if tabla == "catalogos" and es_referencia
            else None
        )
        info_revision = None
        fuente_fila = str(fila.get("_fuente") or "")
        evento_fila = str(fila.get("_evento") or "")
        if fuente_fila and evento_fila:
            info_revision = revisiones_evento.get(
                (fuente_fila, evento_fila)
            )
        if info_revision is None and revisiones:
            fecha = next(
                (
                    fila.get(clave)
                    for clave in ("Fecha_Hora", "fecha_local", "fecha_hora")
                    if fila.get(clave) not in (None, "")
                ),
                "",
            )
            lat = next(
                (
                    fila.get(clave)
                    for clave in (
                        "Latitud",
                        "lat_local",
                        "latitud",
                        "lat_eventquery",
                    )
                    if fila.get(clave) not in (None, "")
                ),
                "",
            )
            lon = next(
                (
                    fila.get(clave)
                    for clave in (
                        "Longitud",
                        "lon_local",
                        "longitud",
                        "lon_eventquery",
                    )
                    if fila.get(clave) not in (None, "")
                ),
                "",
            )
            info_revision = revisiones.get(
                _clave_revision_evento(fecha, lat, lon)
            )
        fila["revision_info"] = info_revision
        clave_fuente = fuente_fila or fuente_mapa
        lista_revision = []
        if clave_fuente and evento_fila:
            lista_revision = (
                solicitudes_por_evento.get(
                    (clave_fuente, evento_fila)
                )
                or []
            )
        if not lista_revision and clave_fuente:
            lista_revision = (
                solicitudes_por_fila.get(
                    (clave_fuente, fila.get("_fila"))
                )
                or []
            )
        fila["revision_solicitudes"] = lista_revision
        if claves_mapa:
            lat = fila.get(claves_mapa[0])
            lon = fila.get(claves_mapa[1])
            fila["_mapa"] = mapa_fila(lat, lon)
            fila["_ubicacion"] = clasificar_ubicacion(lat, lon)
        else:
            fila["_mapa"] = {
                "x": None,
                "y": None,
                "visible": False,
                "ubicacion": "",
            }
            fila["_ubicacion"] = None
        # El minimapa usa la misma paleta base que los mapas grandes.
        if es_referencia:
            fila["_mapa_color"] = colores.color_relleno(
                fuente_mapa,
                {
                    "percibido": fila.get("Percep.")
                    or fila.get("percibido")
                    or ""
                },
            )
        else:
            fila["_mapa_color"] = colores.COLOR_NO_PERCIBIDO
    ruta_artefacto = archivo if "/" in archivo else f"resultados/{archivo}"
    artefacto = next((a for a in job.artifacts if a.ruta == ruta_artefacto), None)
    parametro = PARAMETROS[tabla]
    endpoint = request.endpoint

    def _filtros_query() -> dict[str, str]:
        return {f"f_{clave}": valor for clave, valor in filtros.items()}

    def url_tab(otra: str) -> str:
        return url_for(endpoint, job_id=job.id, **{parametro: otra})

    def url_orden(columna: str) -> str:
        nueva = (
            "desc"
            if tabla_datos["sort"] == columna and tabla_datos["direccion"] == "asc"
            else "asc"
        )
        return url_for(
            endpoint,
            job_id=job.id,
            **{parametro: opcion},
            q=tabla_datos["q"],
            sort=columna,
            dir=nueva,
            **_filtros_query(),
        )

    def url_pagina(numero: int) -> str:
        return url_for(
            endpoint,
            job_id=job.id,
            **{parametro: opcion},
            q=tabla_datos["q"],
            sort=tabla_datos["sort"],
            dir=tabla_datos["direccion"],
            page=numero,
            **_filtros_query(),
        )

    def url_exportar() -> str:
        return url_for(
            "results.exportar",
            job_id=job.id,
            tabla=tabla,
            **{parametro: opcion},
            q=tabla_datos["q"],
            sort=tabla_datos["sort"],
            dir=tabla_datos["direccion"],
            **_filtros_query(),
        )

    def url_exportar_todo() -> str:
        return url_for(
            "results.exportar",
            job_id=job.id,
            tabla=tabla,
            **{parametro: opcion},
            todo=1,
        )

    def url_exportar_seleccionados() -> str:
        return url_for(
            "results.exportar_seleccionados",
            job_id=job.id,
            tabla=tabla,
            **{parametro: opcion},
        )

    def url_actual() -> str:
        return url_for(
            endpoint,
            job_id=job.id,
            **{parametro: opcion},
            q=tabla_datos["q"],
            sort=tabla_datos["sort"],
            dir=tabla_datos["direccion"],
            page=tabla_datos["page"],
            **_filtros_query(),
        )

    def url_detalle(fila: int) -> str:
        return url_for(
            "results.detalle",
            job_id=job.id,
            tabla=tabla,
            opcion=opcion,
            fila=fila,
            volver=url_actual(),
        )

    def url_revisar(fila: int) -> str:
        return url_for(
            "results.revisar_evento",
            job_id=job.id,
            tabla=tabla,
            opcion=opcion,
            fila=fila,
            volver=url_actual(),
            volver_etiqueta="Volver a la tabla",
        )

    def url_miniatura(fila: int) -> str:
        return url_for(
            "results.miniatura",
            job_id=job.id,
            tabla=tabla,
            opcion=opcion,
            fila=fila,
        )

    def url_catalogo() -> str:
        return url_for(
            "results.catalogo",
            job_id=job.id,
            opcion=opcion,
            q=tabla_datos["q"],
            sort=tabla_datos["sort"],
            dir=tabla_datos["direccion"],
            **_filtros_query(),
        )

    volver = url_for("jobs.detalle", job_id=job.id)
    titulo_opcion = dict(opciones)[opcion]

    grupos = None
    if tabla == "repetidos":
        labels = {codigo: _alias(job, codigo) for codigo in _fuentes_job(job)}
        grupos = [dict(grupo) for grupo in rep_grupos(list(labels), labels)]
        for grupo in grupos:
            activo = next(
                (titulo for clave, titulo in grupo["opciones"] if clave == opcion),
                None,
            )
            grupo["activo"] = activo is not None
            grupo["titulo_activo"] = activo or ""

    indice = cargar_indice(ruta_workspace(job.id))
    catalogos = indice.get("catalogos", {})
    fuente_catalogo = opcion if opcion in catalogos else opcion.split("_", 1)[0]
    catalogo_filas = (
        catalogos.get(fuente_catalogo, {}).get("filas") if fuente_catalogo in catalogos else None
    )

    return render_template(
        "results/table.html",
        job=job,
        clave=tabla,
        tabla_config=config,
        opcion=opcion,
        titulo_opcion=titulo_opcion,
        opciones=opciones,
        grupos=grupos,
        tabla=tabla_datos,
        columnas=columnas,
        filtros=filtros,
        artefacto=artefacto,
        parametro=parametro,
        endpoint=endpoint,
        volver=volver,
        catalogo_filas=catalogo_filas,
        url_tab=url_tab,
        url_orden=url_orden,
        url_pagina=url_pagina,
        url_exportar=url_exportar,
        url_exportar_todo=url_exportar_todo,
        url_exportar_seleccionados=url_exportar_seleccionados,
        url_detalle=url_detalle,
        url_revisar=url_revisar,
        url_miniatura=url_miniatura,
        url_catalogo=url_catalogo,
        restringido=restringido,
        catalogo_restringido=catalogo_restringido,
        puede_ver_revisiones=puede_ver_revisiones,
    )


def _fuente_de_repetidos(clave: str) -> str:
    if clave.startswith("publica"):
        return fuentes_manifest.referencia().id
    for definicion in fuentes_manifest.fuentes():
        if clave.startswith(f"{definicion.id}_"):
            return definicion.id
    return clave.split("_", 1)[0]


@results_bp.get("/jobs/<job_id>/resultados/no-publicados")
@login_required
@permiso_requerido("resultados.ver")
def no_publicados(job_id: str):
    return _render_tabla(
        job_id,
        "no_publicados",
        request.args.get("fuente") or fuentes_manifest.default_primary(),
    )


@results_bp.get("/jobs/<job_id>/resultados/no-actualizados")
@login_required
@permiso_requerido("resultados.ver")
def no_actualizados(job_id: str):
    return _render_tabla(
        job_id,
        "no_actualizados",
        request.args.get("fuente") or fuentes_manifest.default_primary(),
    )


@results_bp.get("/jobs/<job_id>/resultados/repetidos")
@login_required
@permiso_requerido("resultados.ver")
def repetidos(job_id: str):
    return _render_tabla(job_id, "repetidos", request.args.get("clave", "publica_amplio"))


@results_bp.get("/jobs/<job_id>/resultados/excluidos")
@login_required
@permiso_requerido("resultados.ver")
def excluidos(job_id: str):
    return _render_tabla(
        job_id, "excluidos", request.args.get("fuente") or ""
    )


@results_bp.get("/jobs/<job_id>/catalogos")
@login_required
@permiso_requerido("catalogos.ver")
def catalogos(job_id: str):
    return _render_tabla(job_id, "catalogos", request.args.get("catalogo") or "")


def _filtros_catalogo() -> dict[str, str]:
    filtros = _filtros()
    if usuario_restringido(current_user):
        filtros = {
            clave: valor
            for clave, valor in filtros.items()
            if clave not in campos_analista()
        }
    return filtros


def _completar_fecha_filtro(valor: str, fin: bool) -> str:
    """Completa una fecha ISO con hora y segundos para el formulario."""
    limpio = str(valor or "").strip().replace("T", " ")
    if not limpio:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", limpio):
        return limpio + (" 23:59:59" if fin else " 00:00:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", limpio):
        return limpio + ":00"
    return limpio


def _limites_fechas_job(job: Job) -> tuple[str, str]:
    """Desde y hasta del trabajo en el formato de los filtros."""
    inicio = (
        job.period_start.strftime("%Y-%m-%d %H:%M:%S")
        if job.period_start
        else ""
    )
    fin = (
        job.period_end.strftime("%Y-%m-%d %H:%M:%S")
        if job.period_end
        else ""
    )
    return inicio, fin


def _acotar_fechas_catalogo(
    filtros: dict[str, str], job: Job
) -> dict[str, str]:
    """Limita los filtros de fecha al período del trabajo."""
    if "Fecha_Hora" not in filtros:
        return filtros
    inicio_job, fin_job = _limites_fechas_job(job)
    if not inicio_job and not fin_job:
        return filtros
    rango = _rangos_de_filtros(
        {"Fecha_Hora": filtros.get("Fecha_Hora", "")}
    ).get("Fecha_Hora", {})
    minimo = _completar_fecha_filtro(rango.get("min", ""), fin=False)
    maximo = _completar_fecha_filtro(rango.get("max", ""), fin=True)
    if inicio_job:
        if not minimo or minimo < inicio_job:
            minimo = inicio_job
        if maximo and maximo < inicio_job:
            maximo = inicio_job
    if fin_job:
        if not maximo or maximo > fin_job:
            maximo = fin_job
        if minimo and minimo > fin_job:
            minimo = fin_job
    if minimo and maximo and minimo > maximo:
        minimo, maximo = maximo, minimo
    if minimo and maximo:
        filtros["Fecha_Hora"] = f"{minimo}..{maximo}"
    elif minimo:
        filtros["Fecha_Hora"] = f">={minimo}"
    elif maximo:
        filtros["Fecha_Hora"] = f"<={maximo}"
    else:
        filtros.pop("Fecha_Hora", None)
    return filtros


def _form_filtros_catalogo(job: Job) -> dict[str, str]:
    """Valores iniciales del panel de filtros del catálogo."""
    filtros = _acotar_fechas_catalogo(_filtros_catalogo(), job)
    inicio_job, fin_job = _limites_fechas_job(job)
    direccion = request.args.get("dir", "asc")
    if direccion not in ("asc", "desc"):
        direccion = "asc"
    valores = {
        "q": request.args.get("q", "").strip(),
        "sort": request.args.get("sort", "").strip(),
        "dir": direccion,
    }
    for clave, prefijo in (
        ("Fecha_Hora", "fecha"),
        ("Latitud", "lat"),
        ("Longitud", "lon"),
        ("Prof.", "prof"),
        ("Mag.", "mag"),
    ):
        rango = _rangos_de_filtros(
            {clave: filtros.get(clave, "")}
        ).get(clave, {})
        minimo = rango.get("min", "")
        maximo = rango.get("max", "")
        if clave == "Fecha_Hora":
            if not minimo:
                minimo = inicio_job
            if not maximo:
                maximo = fin_job
            minimo = _completar_fecha_filtro(minimo, fin=False)
            maximo = _completar_fecha_filtro(maximo, fin=True)
        valores[f"{prefijo}_min"] = minimo
        valores[f"{prefijo}_max"] = maximo
    for clave in (
        "Tipo_mag.",
        "Referencia",
        "referencia",
        "Analista",
        "Analista probable",
    ):
        if clave in filtros:
            valores[clave] = filtros[clave]
    return valores


def _params_catalogo(job_id: str, opcion: str) -> dict:
    params = {
        "job_id": job_id,
        "opcion": opcion,
        "v": catalog_export.VERSION_MAPAS,
    }
    for clave in ("q", "sort", "dir", "zoom"):
        valor = request.args.get(clave, "").strip()
        if valor:
            params[clave] = valor
    for clave, valor in _filtros_catalogo().items():
        params[f"f_{clave}"] = valor
    return params


def _params_lista_catalogo(job_id: str, opcion: str) -> dict:
    params = {"job_id": job_id, "catalogo": opcion}
    for clave in ("q", "sort", "dir"):
        valor = request.args.get(clave, "").strip()
        if valor:
            params[clave] = valor
    for clave, valor in _filtros_catalogo().items():
        params[f"f_{clave}"] = valor
    return params


def _texto_filtros_catalogo(q: str, filtros: dict[str, str]) -> str:
    """Texto legible de los filtros que se aplican al catálogo y sus mapas."""
    if not q and not filtros:
        return "Sin filtros"
    partes = []
    if q:
        partes.append(f'Búsqueda: "{q}"')
    for clave, valor in filtros.items():
        titulo = titulo_columna(clave)
        mostrado = str(valor).replace("T", " ").replace("..", " a ")
        mostrado = re.sub(r"^(>=|<=|>|<|=)\s*", r"\1 ", mostrado)
        partes.append(f"{titulo} {mostrado}".strip())
    return "Filtros aplicados: " + " · ".join(partes)


def _datos_catalogo(
    job: Job,
    opcion: str,
    *,
    incluir_txt: bool = False,
    incluir_origenes: bool = False,
) -> tuple[str, str, dict, dict]:
    if usuario_restringido(current_user) and not codigos_usuario(current_user):
        abort(403)
    opciones = _opciones("catalogos", job)
    titulos = dict(opciones)
    if opcion not in titulos:
        abort(404)
    archivo = _archivo_tabla("catalogos", opcion, job)
    if not archivo:
        abort(404)
    direccion = request.args.get("dir", "asc")
    if direccion not in ("asc", "desc"):
        direccion = "asc"
    filtros = _acotar_fechas_catalogo(_filtros_catalogo(), job)
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "").strip()
    workspace = ruta_workspace(job.id)
    datos = catalog_export.preparar_catalogo(
        workspace,
        archivo,
        opcion,
        q=q,
        filtros=filtros,
        sort=sort,
        direccion=direccion,
        ocultar_analista=usuario_restringido(current_user),
        incluir_txt=incluir_txt,
    )
    if canonical.ruta_origenes(workspace, opcion).is_file():
        comparaciones = origins.leer(workspace, opcion)
        etiqueta = "Solución alternativa"
        if incluir_origenes:
            for fila in datos["filas"]:
                item = origins.para_fila(
                    comparaciones, str(fila.get("_evento") or "")
                )
                fila[etiqueta] = item["etiqueta"] if item else "—"
            if etiqueta not in datos["campos"]:
                datos["campos"].append(etiqueta)
        datos["origenes_resumen"] = origins.resumen(
            workspace, opcion, comparaciones=comparaciones
        )
    else:
        etiqueta = "Solución alternativa"
        if etiqueta in datos["campos"]:
            datos["campos"].remove(etiqueta)
        for fila in datos["filas"]:
            fila.pop(etiqueta, None)
    cache_key = hashlib.sha1(
        json.dumps(
            {
                "job": job.id,
                "opcion": opcion,
                "q": q,
                "filtros": filtros,
                "sort": sort,
                "direccion": direccion,
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    texto_filtros = _texto_filtros_catalogo(q, filtros)
    resumen = catalog_export.resumen_mapa(
        titulos[opcion], datos["total"], texto_filtros, job.id
    )
    return archivo, titulos[opcion], datos, {
        "cache_key": cache_key,
        "resumen": resumen,
        "filtros_texto": texto_filtros,
    }


def _trabajo_canonico_desactualizado(job: Job, opcion: str) -> bool:
    """True si el trabajo no tiene los bloques normalizados esperados."""
    fuente = next(
        (source for source in job.sources if source.kind == opcion),
        None,
    )
    if fuente is None:
        return False
    try:
        formato = formato_info(fuente.format_efectivo)
    except ValueError:
        return False
    if not formato.requiere_calidad_extendida:
        return False
    meta = canonical.leer_meta(ruta_workspace(job.id), opcion)
    resumen = (meta or {}).get("quality_blocks")
    if not resumen:
        return True
    if resumen.get("events", 0) <= 0:
        return False
    return any(
        resumen.get(f"with_{bloque}", 0) == 0
        for bloque in formato.bloques_calidad_requeridos
    )


def _planta_catalogo(datos: dict, clave: str | None = None):
    plantas = datos.get("plantas", [])
    if clave:
        return next((planta for planta in plantas if planta["clave"] == clave), None)
    return next(
        (planta for planta in plantas if planta["clave"] == "nacional"),
        plantas[0] if plantas else None,
    )


def _resumen_planta(
    titulo: str,
    planta: dict,
    filtros: str,
    job_id: str,
    vista: str = "regional",
) -> dict:
    mapa = planta["titulo"]
    if vista == "local":
        mapa += " · local"
    return catalog_export.resumen_mapa(
        titulo,
        planta["total"],
        filtros,
        job_id,
        mapa=mapa,
    )


@results_bp.get("/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo")
@login_required
@permiso_requerido("catalogos.ver")
def catalogo(job_id: str, opcion: str):
    """Vista previa del catálogo sanitizado, sus mapas y descargas."""
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(job, opcion)
    if request.args.get("aplicado") == "1":
        total = datos["total"]
        cantidad = f"{total} evento" + ("" if total == 1 else "s")
        verbo = "coincide" if total == 1 else "coinciden"
        flash(
            f"Se aplicaron los filtros. {cantidad} {verbo}.",
            "success",
        )
    elif request.args.get("limpiado") == "1":
        flash(
            "Se limpiaron los filtros. Se muestran todos los eventos "
            "del catálogo.",
            "info",
        )
    params = _params_catalogo(job.id, opcion)
    return render_template(
        "results/catalogo.html",
        job=job,
        opcion=opcion,
        titulo=titulo,
        datos=datos,
        columnas_filtro=datos.get("columnas_filtro", []),
        filtros_form=_form_filtros_catalogo(job),
        filtros_texto=extra.get("filtros_texto", ""),
        fecha_min_job=_limites_fechas_job(job)[0],
        fecha_max_job=_limites_fechas_job(job)[1],
        zoom_opciones=ZOOM_MAPAS,
        zoom_actual=f"{_zoom_solicitado():g}",
        version_mapas=catalog_export.VERSION_MAPAS,
        url_csv=url_for("results.catalogo_csv", **params),
        url_txt=url_for("results.catalogo_txt", **params),
        url_ver_csv=url_for(
            "results.catalogo_ver", formato="csv", **params
        ),
        url_ver_txt=url_for(
            "results.catalogo_ver", formato="txt", **params
        ),
        url_ver_zip=url_for(
            "results.catalogo_ver", formato="zip", **params
        ),
        url_planta=lambda clave, vista="regional": url_for(
            "results.catalogo_planta_territorio",
            clave=clave,
            vista=vista,
            **params,
        ),
        url_zip=url_for("results.catalogo_zip", **params),
        url_completo=url_for("results.catalogo_completo_zip", **params),
        url_vista=url_for("results.catalogo_eventos_arribos", **params),
        puede_catalogo_completo=(
            tiene_rol(current_user, "admin", "supervisor")
            and tiene_permiso(current_user, "trabajos.descargar")
        ),
        catalogo_completo_activo=bool(
            current_app.config.get("RCS_CATALOGO_COMPLETO_ACTIVO", True)
        ),
        url_volver=url_for(
            "results.catalogos", **_params_lista_catalogo(job.id, opcion)
        ),
        url_perfil=lambda perfil_id, modo: url_for(
            "results.catalogo_perfil",
            perfil_id=perfil_id,
            modo=modo,
            **params,
        ),
    )


@results_bp.get("/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo.csv")
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_csv(job_id: str, opcion: str):
    job = _job(job_id)
    _archivo, titulo, datos, _extra = _datos_catalogo(
        job, opcion, incluir_origenes=True
    )
    datos_csv = catalog_export.csv_catalogo(datos)
    nombre = f"catalogo_{opcion}_{job.inicio14[:8]}_{job.fin14[:8]}.csv"
    registrar(
        "download",
        entity=nombre,
        meta={"catalogo": opcion, "filas": datos["total"]},
    )
    return send_file(
        BytesIO(datos_csv),
        mimetype="text/csv",
        as_attachment=True,
        download_name=nombre,
    )


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo.txt"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_txt(job_id: str, opcion: str):
    job = _job(job_id)
    _archivo, _titulo, datos, _extra = _datos_catalogo(
        job, opcion, incluir_txt=True
    )
    nombre = f"catalogo_{opcion}_{job.inicio14[:8]}_{job.fin14[:8]}.txt"
    registrar(
        "download",
        entity=nombre,
        meta={"catalogo": opcion, "filas": datos["total"]},
    )
    return send_file(
        BytesIO(str(datos.get("txt", "")).encode("utf-8")),
        mimetype="text/plain; charset=utf-8",
        as_attachment=True,
        download_name=nombre,
    )


PREVIEW_CATALOGO_FILAS = 100

ZOOM_MAPAS = (
    ("0.5", "50 % (más contexto)"),
    ("0.75", "75 %"),
    ("1", "100 %"),
    ("1.5", "150 %"),
    ("2", "200 %"),
)


def _zoom_solicitado() -> float:
    try:
        zoom = float(request.args.get("zoom", "1"))
    except (TypeError, ValueError):
        zoom = 1.0
    return min(2.0, max(0.5, zoom))


def _vista_planta_solicitada() -> str:
    vista = request.args.get("vista", "regional")
    return vista if vista in ("regional", "local") else "regional"


def _nombre_catalogo(job: Job, opcion: str, extension: str) -> str:
    return (
        f"catalogo_{opcion}_{job.inicio14[:8]}_{job.fin14[:8]}"
        f".{extension}"
    )


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/ver/<formato>"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_ver(job_id: str, opcion: str, formato: str):
    """Vista previa del CSV, TXT o contenido del ZIP del catálogo."""
    if formato not in ("csv", "txt", "zip"):
        abort(404)
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(
        job,
        opcion,
        incluir_txt=formato in ("txt", "zip"),
        incluir_origenes=formato in ("csv", "zip"),
    )
    params = _params_catalogo(job.id, opcion)
    contexto = {
        "job": job,
        "opcion": opcion,
        "titulo": titulo,
        "formato": formato,
        "datos": datos,
        "filtros_texto": extra.get("filtros_texto", ""),
        "url_volver": url_for("results.catalogo", **params),
    }

    if formato == "csv":
        filas = datos.get("filas", [])
        contexto.update(
            {
                "nombre_archivo": _nombre_catalogo(job, opcion, "csv"),
                "url_descarga": url_for("results.catalogo_csv", **params),
                "campos": datos.get("campos", []),
                "filas_muestra": filas[:PREVIEW_CATALOGO_FILAS],
                "total": len(filas),
                "limite": PREVIEW_CATALOGO_FILAS,
            }
        )
    elif formato == "txt":
        lineas = str(datos.get("txt", "")).splitlines()
        contexto.update(
            {
                "nombre_archivo": _nombre_catalogo(job, opcion, "txt"),
                "url_descarga": url_for("results.catalogo_txt", **params),
                "texto_muestra": "\n".join(
                    lineas[:PREVIEW_CATALOGO_FILAS]
                ),
                "total": len(lineas),
                "limite": PREVIEW_CATALOGO_FILAS,
            }
        )
    else:
        incluir_plantas, variante, sin_leyenda = _opciones_zip()
        zoom = _zoom_solicitado()
        params_zip = dict(params)
        params_zip["plantas"] = "1" if incluir_plantas else "0"
        params_zip["perfiles"] = variante
        params_zip["zoom"] = f"{zoom:g}"
        if sin_leyenda:
            params_zip["sin_leyenda"] = "1"
        csv = catalog_export.csv_catalogo(datos)
        texto = str(datos.get("txt", ""))
        leeme = catalog_export.leeme_catalogo(
            titulo,
            datos["total"],
            extra.get("filtros_texto", ""),
            job.id,
        )
        entradas = [
            {
                "nombre": "catalogo.csv",
                "tamano": len(csv),
                "detalle": "Tabla de eventos filtrada.",
            },
            {
                "nombre": "catalogo.txt",
                "tamano": len(texto.encode("utf-8")),
                "detalle": "TXT tabulado sin encabezado.",
            },
            {
                "nombre": "LEEME.txt",
                "tamano": len(leeme.encode("utf-8")),
                "detalle": "Formato, filtros y notas.",
            },
        ]
        if incluir_plantas:
            for planta in datos["plantas"]:
                entradas.append(
                    {
                        "nombre": f"planta_{planta['clave']}.png",
                        "tamano": None,
                        "detalle": "Mapa de planta regional.",
                    }
                )
                if planta.get("vista_local"):
                    entradas.append(
                        {
                            "nombre": (
                                f"planta_{planta['clave']}_local.png"
                            ),
                            "tamano": None,
                            "detalle": "Mapa de planta local.",
                        }
                    )
        for perfil_id in datos["perfiles"]:
            if variante in ("solo", "ambos"):
                entradas.append(
                    {
                        "nombre": f"perfil_{perfil_id}.png",
                        "tamano": None,
                        "detalle": "Mapa de solo perfil.",
                    }
                )
            if variante in ("con_planta", "ambos"):
                entradas.append(
                    {
                        "nombre": f"perfil_{perfil_id}_planta.png",
                        "tamano": None,
                        "detalle": "Mapa de perfil + planta.",
                    }
                )
        contexto.update(
            {
                "nombre_archivo": _nombre_catalogo(job, opcion, "zip"),
                "url_descarga": url_for("results.catalogo_zip", **params_zip),
                "entradas": entradas,
                "leeme": leeme,
                "sin_leyenda": sin_leyenda,
                "incluir_plantas": incluir_plantas,
                "variante": variante,
                "zoom": zoom,
                "zoom_pct": int(round(zoom * 100)),
            }
        )

    plantilla = (
        "results/catalogo_ver_embed.html"
        if request.args.get("embed") == "1"
        else "results/catalogo_ver.html"
    )
    return render_template(plantilla, **contexto)


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo-completo.zip"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_completo_zip(job_id: str, opcion: str):
    """Descarga eventos, arribos y resumen por estación del catálogo filtrado."""
    if not current_app.config.get("RCS_CATALOGO_COMPLETO_ACTIVO", True):
        abort(404)
    if not tiene_rol(current_user, "admin", "supervisor"):
        abort(403)
    if not tiene_permiso(current_user, "trabajos.descargar"):
        abort(403)
    job = _job(job_id)
    _archivo, _titulo, datos, extra = _datos_catalogo(job, opcion)
    ids = set(datos.get("ids_filtrados") or [])
    if not ids:
        abort(404)

    with tempfile.NamedTemporaryFile(
        suffix=".zip", delete=False
    ) as temporal:
        destino = Path(temporal.name)
    try:
        ruta, totales = catalogo_completo_service.generar(
            job,
            opcion,
            ids=ids,
            filtros_texto=extra.get("filtros_texto", ""),
            destino=destino,
        )
    except catalogo_completo_service.CatalogoCompletoError as exc:
        destino.unlink(missing_ok=True)
        abort(400, description=str(exc))

    nombre = (
        f"catalogo_completo_{opcion}_"
        f"{job.inicio14[:8]}_{job.fin14[:8]}.zip"
    )
    registrar(
        "download",
        entity=nombre,
        meta={
            "catalogo": opcion,
            "eventos": totales["eventos"],
            "arribos": totales["arribos"],
            "estaciones": totales["estaciones"],
        },
    )

    @after_this_request
    def _limpiar_temporal(respuesta):
        try:
            ruta.unlink()
        except OSError:
            pass
        return respuesta

    return send_file(
        ruta,
        mimetype="application/zip",
        as_attachment=True,
        download_name=nombre,
    )


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/eventos-arribos"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_eventos_arribos(job_id: str, opcion: str):
    """Vista ordenada de lo que contiene el catálogo completo."""
    if not current_app.config.get("RCS_CATALOGO_COMPLETO_ACTIVO", True):
        abort(404)
    if not tiene_rol(current_user, "admin", "supervisor"):
        abort(403)
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(job, opcion)
    trabajo_desactualizado = _trabajo_canonico_desactualizado(job, opcion)
    ids = set(datos.get("ids_filtrados") or [])
    if not ids:
        abort(404)

    tab = request.args.get("tab", "eventos")
    if tab not in ("eventos", "arribos", "estaciones", "leeme"):
        tab = "eventos"
    try:
        page_eventos = max(1, int(request.args.get("page_eventos", "1")))
    except ValueError:
        page_eventos = 1
    try:
        page_arribos = max(1, int(request.args.get("page_arribos", "1")))
    except ValueError:
        page_arribos = 1
    try:
        page_estaciones = max(
            1, int(request.args.get("page_estaciones", "1"))
        )
    except ValueError:
        page_estaciones = 1

    eventos = catalogo_completo_service.cargar_eventos(job, opcion, ids)
    por_evento = {
        evento.get("event_id"): evento for evento in eventos
    }
    filas_eventos = [
        catalogo_completo_service._aplanar_evento(evento)
        for evento in eventos
    ]
    filas_eventos.sort(key=lambda fila: fila.get("event_time") or "")
    total_eventos = len(filas_eventos)
    if not total_eventos:
        abort(404)

    per_eventos = 50
    total_pag_eventos = max(
        1, (total_eventos + per_eventos - 1) // per_eventos
    )
    page_eventos = min(page_eventos, total_pag_eventos)
    inicio_eventos = (page_eventos - 1) * per_eventos
    eventos_pagina = filas_eventos[
        inicio_eventos : inicio_eventos + per_eventos
    ]

    filtros_arribos = {
        clave: request.args.get(clave, "").strip()
        for clave in ("evento", "estacion", "fase", "usada")
    }
    filtros_arribos = {
        clave: valor for clave, valor in filtros_arribos.items() if valor
    }
    total_arribos, arribos_pagina = (
        catalogo_completo_service.pagina_arribos(
            job,
            opcion,
            ids,
            page=page_arribos,
            per_page=100,
            filtros=filtros_arribos,
            eventos=por_evento,
        )
    )
    total_pag_arribos = max(1, (total_arribos + 99) // 100)
    page_arribos = min(page_arribos, total_pag_arribos)

    resumen = catalogo_completo_service.resumen_estaciones(
        job, opcion, ids
    )
    total_estaciones = len(resumen)
    per_estaciones = 100
    total_pag_estaciones = max(
        1, (total_estaciones + per_estaciones - 1) // per_estaciones
    )
    page_estaciones = min(page_estaciones, total_pag_estaciones)
    inicio_estaciones = (page_estaciones - 1) * per_estaciones
    estaciones_pagina = resumen[
        inicio_estaciones : inicio_estaciones + per_estaciones
    ]

    totales = {
        "eventos": total_eventos,
        "arribos": total_arribos,
        "estaciones": total_estaciones,
    }
    leeme = catalogo_completo_service.texto_leeme(
        job, opcion, totales, extra.get("filtros_texto", "")
    )

    params_base = _params_catalogo(job.id, opcion)

    def url_tab(nombre: str) -> str:
        return url_for(
            "results.catalogo_eventos_arribos",
            **{**params_base, "tab": nombre},
        )

    def url_pagina_eventos(numero: int) -> str:
        return url_for(
            "results.catalogo_eventos_arribos",
            **{
                **params_base,
                "tab": "eventos",
                "page_eventos": numero,
            },
        )

    def url_pagina_arribos(numero: int) -> str:
        return url_for(
            "results.catalogo_eventos_arribos",
            **{
                **params_base,
                "tab": "arribos",
                "page_arribos": numero,
                **filtros_arribos,
            },
        )

    def url_pagina_estaciones(numero: int) -> str:
        return url_for(
            "results.catalogo_eventos_arribos",
            **{
                **params_base,
                "tab": "estaciones",
                "page_estaciones": numero,
            },
        )

    return render_template(
        "results/eventos_arribos.html",
        job=job,
        opcion=opcion,
        titulo=titulo,
        trabajo_desactualizado=trabajo_desactualizado,
        tab=tab,
        totales=totales,
        filtros_texto=extra.get("filtros_texto", ""),
        eventos=eventos_pagina,
        total_eventos=total_eventos,
        page_eventos=page_eventos,
        total_pag_eventos=total_pag_eventos,
        arribos=arribos_pagina,
        total_arribos=total_arribos,
        page_arribos=page_arribos,
        total_pag_arribos=total_pag_arribos,
        filtros_arribos=filtros_arribos,
        estaciones=estaciones_pagina,
        total_estaciones=total_estaciones,
        page_estaciones=page_estaciones,
        total_pag_estaciones=total_pag_estaciones,
        leeme=leeme,
        grupos_evento=catalogo_completo_service.GRUPOS_EVENTO_RESUMEN,
        cabecera_arribos=catalogo_completo_service.CABECERA_ARRIBOS,
        cabecera_estaciones=catalogo_completo_service.CABECERA_ESTACIONES,
        etiqueta_evento=catalogo_completo_service.etiqueta_evento,
        etiqueta_arribo=catalogo_completo_service.etiqueta_arribo,
        etiqueta_estacion=catalogo_completo_service.etiqueta_estacion,
        url_tab=url_tab,
        url_pagina_eventos=url_pagina_eventos,
        url_pagina_arribos=url_pagina_arribos,
        url_pagina_estaciones=url_pagina_estaciones,
        url_volver=url_for("results.catalogo", **params_base),
        url_filtros=url_for(
            "results.catalogos",
            **_params_lista_catalogo(job.id, opcion),
        ),
        url_descarga=url_for(
            "results.catalogo_completo_zip", **params_base
        ),
        url_ficha=lambda event_id: url_for(
            "results.catalogo_evento_ficha",
            event_id=event_id,
            **params_base,
        ),
    )


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/eventos-arribos/"
    "evento/<event_id>"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_evento_ficha(job_id: str, opcion: str, event_id: str):
    """Ficha con todos los parámetros de un evento del catálogo completo."""
    if not current_app.config.get("RCS_CATALOGO_COMPLETO_ACTIVO", True):
        abort(404)
    if not tiene_rol(current_user, "admin", "supervisor"):
        abort(403)
    job = _job(job_id)
    _archivo, titulo, datos, _extra = _datos_catalogo(job, opcion)
    trabajo_desactualizado = _trabajo_canonico_desactualizado(job, opcion)
    ids = set(datos.get("ids_filtrados") or [])
    if event_id not in ids:
        abort(404)
    eventos = catalogo_completo_service.cargar_eventos(
        job, opcion, {event_id}
    )
    if not eventos:
        abort(404)
    evento = eventos[0]
    fila = catalogo_completo_service._aplanar_evento(evento)
    datos_evento = catalogo_completo_service.datos_evento(
        job, opcion, evento, titulo
    )
    params_base = _params_catalogo(job.id, opcion)
    url_ficha = url_for(
        "results.catalogo_evento_ficha",
        event_id=event_id,
        **params_base,
    )
    url_mapa_offline = url_for(
        "results.catalogo_evento_ficha",
        event_id=event_id,
        mapa="offline",
        **params_base,
    )
    url_mapa_online = url_for(
        "results.catalogo_evento_ficha",
        event_id=event_id,
        mapa="online",
        **params_base,
    )
    raw_index = fila.get("raw_index")
    try:
        raw_index = int(raw_index)
    except (TypeError, ValueError):
        raw_index = None
    url_detalle_completo = None
    if raw_index is not None:
        url_detalle_completo = url_for(
            "results.detalle",
            job_id=job.id,
            tabla="catalogos",
            opcion=opcion,
            fila=raw_index,
            volver=url_ficha,
            volver_etiqueta="Volver a la ficha",
        )
    return render_template(
        "results/evento_catalogo.html",
        job=job,
        opcion=opcion,
        titulo=titulo,
        trabajo_desactualizado=trabajo_desactualizado,
        evento=evento,
        fila=fila,
        fecha_evento=catalogo_completo_service.fecha_texto(
            evento.get("event_time")
        ),
        json_texto=json.dumps(evento, ensure_ascii=False, indent=2),
        grupos_evento=catalogo_completo_service.GRUPOS_EVENTO_FICHA,
        etiqueta_evento=catalogo_completo_service.etiqueta_evento,
        grupos_arribos=datos_evento["grupos"],
        columnas_arribos_evento=(
            catalogo_completo_service.COLUMNAS_ARRIBOS_EVENTO
        ),
        estaciones_evento=datos_evento["estaciones"],
        columnas_estaciones_evento=(
            catalogo_completo_service.COLUMNAS_ESTACIONES_EVENTO
        ),
        totales_evento=datos_evento["totales"],
        puntos_mapa=datos_evento["puntos_mapa"],
        estaciones_mapa=datos_evento["estaciones_mapa"],
        tiene_epicentro=datos_evento["tiene_epicentro"],
        mapa_modo=modo_mapa(request.args.get("mapa")),
        url_mapa_offline=url_mapa_offline,
        url_mapa_online=url_mapa_online,
        url_detalle_completo=url_detalle_completo,
        url_volver=url_for(
            "results.catalogo_eventos_arribos",
            **{**params_base, "tab": "eventos"},
        ),
        url_arribos=url_for(
            "results.catalogo_eventos_arribos",
            **{
                **params_base,
                "tab": "arribos",
                "evento": event_id,
            },
        ),
    )


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo/planta/<clave>.png"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_planta_territorio(job_id: str, opcion: str, clave: str):
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(job, opcion)
    planta = _planta_catalogo(datos, clave)
    if planta is None:
        abort(404)
    vista = _vista_planta_solicitada()
    if vista == "local" and not planta.get("vista_local"):
        vista = "regional"
    png = catalog_export.mapa_planta(
        ruta_workspace(job.id),
        planta,
        opcion,
        cache_key=extra["cache_key"],
        resumen=_resumen_planta(
            titulo, planta, extra["filtros_texto"], job.id, vista=vista
        ),
        sin_leyenda=_sin_leyenda_solicitada(),
        zoom=_zoom_solicitado(),
        vista=vista,
    )
    if not png:
        abort(404)
    return send_file(BytesIO(png), mimetype="image/png", max_age=0)


@results_bp.get("/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo/planta.png")
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_planta(job_id: str, opcion: str):
    """Compatibilidad: planta nacional, o la primera disponible."""
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(job, opcion)
    planta = _planta_catalogo(datos)
    if planta is None:
        abort(404)
    vista = _vista_planta_solicitada()
    if vista == "local" and not planta.get("vista_local"):
        vista = "regional"
    png = catalog_export.mapa_planta(
        ruta_workspace(job.id),
        planta,
        opcion,
        cache_key=extra["cache_key"],
        resumen=_resumen_planta(
            titulo, planta, extra["filtros_texto"], job.id, vista=vista
        ),
        sin_leyenda=_sin_leyenda_solicitada(),
        zoom=_zoom_solicitado(),
        vista=vista,
    )
    if not png:
        abort(404)
    return send_file(BytesIO(png), mimetype="image/png", max_age=0)


@results_bp.get(
    "/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo/perfil/<perfil_id>.png"
)
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_perfil(job_id: str, opcion: str, perfil_id: str):
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(job, opcion)
    if perfil_id not in datos["perfiles"]:
        abort(404)
    modo = request.args.get("modo", "auto")
    if modo not in ("auto", "perfil"):
        abort(404)
    eventos = [
        evento
        for evento in datos["eventos"]
        if evento.get("perfil") == perfil_id
    ]
    resumen = catalog_export.resumen_mapa(
        titulo,
        len(eventos),
        extra["filtros_texto"],
        job.id,
        mapa=(
            f"Perfil {perfil_id}"
            if modo == "perfil"
            else f"Perfil {perfil_id} + planta"
        ),
    )
    png = catalog_export.mapa_perfil(
        ruta_workspace(job.id),
        datos,
        opcion,
        perfil_id,
        cache_key=extra["cache_key"],
        resumen=resumen,
        modo=modo,
        sin_leyenda=_sin_leyenda_solicitada(),
        zoom=_zoom_solicitado(),
    )
    if not png:
        abort(404)
    return send_file(BytesIO(png), mimetype="image/png", max_age=0)


def _sin_leyenda_solicitada() -> bool:
    """True si el mapa se pide solo con puntos, sin leyenda ni encabezado."""
    return request.args.get("sin_leyenda", "0").strip().lower() in (
        "1",
        "true",
        "si",
        "sí",
        "yes",
        "on",
    )


def _opciones_zip() -> tuple[bool, str, bool]:
    """Opciones del ZIP: mapas de planta, variante de perfiles y leyenda."""
    incluir_plantas = request.args.get("plantas", "1") not in (
        "0",
        "false",
        "no",
    )
    perfiles = request.args.get("perfiles", "ambos")
    if perfiles not in ("solo", "con_planta", "ambos"):
        perfiles = "ambos"
    return incluir_plantas, perfiles, _sin_leyenda_solicitada()


@results_bp.get("/jobs/<job_id>/resultados/catalogos/<opcion>/catalogo.zip")
@login_required
@permiso_requerido("catalogos.ver")
def catalogo_zip(job_id: str, opcion: str):
    job = _job(job_id)
    _archivo, titulo, datos, extra = _datos_catalogo(
        job, opcion, incluir_txt=True, incluir_origenes=True
    )
    incluir_plantas, variante, sin_leyenda = _opciones_zip()
    zoom = _zoom_solicitado()
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archivo_zip:
        archivo_zip.writestr(
            "catalogo.csv", catalog_export.csv_catalogo(datos)
        )
        archivo_zip.writestr("catalogo.txt", datos.get("txt", ""))
        archivo_zip.writestr(
            "LEEME.txt",
            catalog_export.leeme_catalogo(
                titulo,
                datos["total"],
                extra["filtros_texto"],
                job.id,
            ),
        )
        if incluir_plantas:
            for planta in datos["plantas"]:
                png = catalog_export.mapa_planta(
                    ruta_workspace(job.id),
                    planta,
                    opcion,
                    cache_key=extra["cache_key"],
                    resumen=_resumen_planta(
                        titulo, planta, extra["filtros_texto"], job.id
                    ),
                    sin_leyenda=sin_leyenda,
                    zoom=zoom,
                    vista="regional",
                )
                if png:
                    archivo_zip.writestr(
                        f"planta_{planta['clave']}.png", png
                    )
                if planta.get("vista_local"):
                    local = catalog_export.mapa_planta(
                        ruta_workspace(job.id),
                        planta,
                        opcion,
                        cache_key=extra["cache_key"],
                        resumen=_resumen_planta(
                            titulo,
                            planta,
                            extra["filtros_texto"],
                            job.id,
                            vista="local",
                        ),
                        sin_leyenda=sin_leyenda,
                        zoom=zoom,
                        vista="local",
                    )
                    if local:
                        archivo_zip.writestr(
                            f"planta_{planta['clave']}_local.png", local
                        )
        for perfil_id in datos["perfiles"]:
            eventos = [
                evento
                for evento in datos["eventos"]
                if evento.get("perfil") == perfil_id
            ]
            resumen = catalog_export.resumen_mapa(
                titulo,
                len(eventos),
                extra["filtros_texto"],
                job.id,
                mapa=f"Perfil {perfil_id}",
            )
            if variante in ("solo", "ambos"):
                solo = catalog_export.mapa_perfil(
                    ruta_workspace(job.id),
                    datos,
                    opcion,
                    perfil_id,
                    cache_key=extra["cache_key"],
                    resumen=resumen,
                    modo="perfil",
                    sin_leyenda=sin_leyenda,
                    zoom=zoom,
                )
                if solo:
                    archivo_zip.writestr(
                        f"perfil_{perfil_id}.png", solo
                    )
            if variante in ("con_planta", "ambos"):
                contexto = catalog_export.mapa_perfil(
                    ruta_workspace(job.id),
                    datos,
                    opcion,
                    perfil_id,
                    cache_key=extra["cache_key"],
                    resumen=resumen,
                    modo="auto",
                    sin_leyenda=sin_leyenda,
                    zoom=zoom,
                )
                if contexto:
                    archivo_zip.writestr(
                        f"perfil_{perfil_id}_planta.png", contexto
                    )
    buffer.seek(0)
    nombre = f"catalogo_{opcion}_{job.inicio14[:8]}_{job.fin14[:8]}.zip"
    registrar(
        "download",
        entity=nombre,
        meta={"catalogo": opcion, "filas": datos["total"]},
    )
    return send_file(
        buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name=nombre,
    )


@results_bp.get("/jobs/<job_id>/resultados/<tabla>/exportar")
@login_required
@permiso_requerido("resultados.exportar")
def exportar(job_id: str, tabla: str):
    job = _job(job_id)
    if tabla == "catalogos" and usuario_restringido(current_user):
        abort(403)
    config, _opciones, opcion = _opcion_valida(tabla, job)
    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    direccion = request.args.get("dir", "asc")
    if direccion not in ("asc", "desc"):
        direccion = "asc"
    # ``todo=1`` descarga el archivo completo; sin él se respetan filtros y orden.
    todo = request.args.get("todo") == "1"

    datos, total = exportar_csv(
        ruta_workspace(job.id),
        archivo,
        q="" if todo else request.args.get("q", "").strip(),
        filtros={} if todo else _filtros(),
        sort="" if todo else request.args.get("sort", "").strip(),
        direccion="asc" if todo else direccion,
        predicado=(
            (lambda fila: evento_visible(fila, current_user))
            if usuario_restringido(current_user) and tabla != "catalogos"
            else None
        ),
        anotar=(
            None
            if tabla == "excluidos"
            else _anotar_exportacion(ruta_workspace(job.id), tabla, opcion)
        ),
    )
    if not datos:
        abort(404)

    sufijo = "_todo" if todo else ""
    nombre = f"{tabla}_{opcion}{sufijo}_{job.inicio14[:8]}_{job.fin14[:8]}.csv"
    registrar(
        "download",
        entity=nombre,
        meta={
            "ruta": archivo if "/" in archivo else f"resultados/{archivo}",
            "filas": total,
            "todo": todo,
        },
    )
    return send_file(
        BytesIO(datos),
        mimetype="text/csv",
        as_attachment=True,
        download_name=nombre,
    )


@results_bp.post(
    "/jobs/<job_id>/resultados/<tabla>/exportar-seleccionados"
)
@login_required
@permiso_requerido("resultados.exportar")
def exportar_seleccionados(job_id: str, tabla: str):
    """Descarga solo las filas marcadas, aunque estén ocultas por el filtro."""
    job = _job(job_id)
    if tabla == "catalogos" and usuario_restringido(current_user):
        abort(403)
    _config, _opciones, opcion = _opcion_valida(tabla, job)
    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    filas_ids = []
    for valor in request.form.getlist("filas"):
        try:
            filas_ids.append(int(valor))
        except (TypeError, ValueError):
            continue
    if not filas_ids:
        abort(400)

    datos, total = exportar_seleccionados_csv(
        ruta_workspace(job.id),
        archivo,
        filas_ids,
        predicado=(
            (lambda fila: evento_visible(fila, current_user))
            if usuario_restringido(current_user) and tabla != "catalogos"
            else None
        ),
        anotar=(
            None
            if tabla == "excluidos"
            else _anotar_exportacion(ruta_workspace(job.id), tabla, opcion)
        ),
    )
    if not datos or not total:
        abort(404)

    nombre = (
        f"{tabla}_{opcion}_seleccion_"
        f"{job.inicio14[:8]}_{job.fin14[:8]}.csv"
    )
    registrar(
        "download",
        entity=nombre,
        meta={
            "ruta": archivo if "/" in archivo else f"resultados/{archivo}",
            "filas": total,
            "seleccionados": True,
        },
    )
    return send_file(
        BytesIO(datos),
        mimetype="text/csv",
        as_attachment=True,
        download_name=nombre,
    )


@results_bp.get("/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>/miniatura.png")
@login_required
@permiso_requerido("catalogos.ver")
def miniatura(job_id: str, tabla: str, opcion: str, fila: int):
    job = _job(job_id)
    if tabla != "catalogos" and not tiene_permiso(current_user, "resultados.ver"):
        abort(403)
    if tabla not in TABLAS:
        abort(404)
    if tabla == "excluidos":
        abort(404)
    if opcion not in [clave for clave, _titulo in _opciones(tabla, job)]:
        abort(404)
    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    leido = leer_filas(ruta_workspace(job.id), archivo)
    if leido is None:
        abort(404)
    _columnas, filas = leido
    if fila < 0 or fila >= len(filas):
        abort(404)
    if usuario_restringido(current_user) and not evento_visible(
        filas[fila], current_user
    ):
        abort(403)
    png = generar_miniatura(ruta_workspace(job.id), tabla, archivo, filas, fila)
    return send_file(BytesIO(png), mimetype="image/png", max_age=86400)


def _texto_numero_cruce(valor, decimales=1, sufijo=""):
    try:
        return f"{float(valor):.{decimales}f}{sufijo}"
    except (TypeError, ValueError):
        return "—"


def _texto_coord_cruce(item: dict) -> str:
    return (
        f"{_texto_numero_cruce(item.get('lat'), 2)}, "
        f"{_texto_numero_cruce(item.get('lon'), 2)}"
    )


def _resumen_mapa_cruce(job_id: str, evento: dict, candidato: dict) -> dict:
    diferencias = evento.get("diferencias") or {}
    partes = [
        f"Δt {_texto_numero_cruce(candidato.get('dt_seg'), 1, ' s')}",
        f"distancia {_texto_numero_cruce(candidato.get('dist_km'), 1, ' km')}",
    ]
    if diferencias.get("profundidad") is not None:
        partes.append(
            f"Δprof {diferencias['profundidad']:+.1f} km"
        )
    if diferencias.get("magnitud") is not None:
        partes.append(f"Δmag {diferencias['magnitud']:+.1f}")
    estado = (
        "Compatible"
        if candidato.get("clasificacion") == "compatible"
        else "Cercano"
    )
    motivo = candidato.get("motivo_clasificacion") or ""
    subtitulo = [" · ".join(partes)]
    criterio = (evento.get("criterio") or {}).get("texto")
    if criterio:
        subtitulo.append(criterio)
    return {
        "titulo": (
            "Comparación · "
            f"{evento.get('evento') or ('fila ' + str(evento.get('fila')))}"
            " vs "
            f"{candidato.get('evento_local') or candidato.get('fecha_local')}"
        ),
        "subtitulo": subtitulo,
        "filas": [
            (
                f"Eventquery: {evento.get('fecha') or '—'} · "
                f"{_texto_coord_cruce(evento)} · "
                f"{_texto_numero_cruce(evento.get('profundidad'), 1, ' km')} · "
                f"{evento.get('tipo_mag') or ''} "
                f"{_texto_numero_cruce(evento.get('magnitud'), 1)}"
            ),
            (
                f"{candidato.get('etiqueta') or candidato.get('fuente')}: "
                f"{candidato.get('fecha_local') or '—'} · "
                f"{_texto_coord_cruce(candidato)} · "
                f"{_texto_numero_cruce(candidato.get('profundidad'), 1, ' km')} · "
                f"{candidato.get('tipo_mag') or ''} "
                f"{_texto_numero_cruce(candidato.get('magnitud'), 1)}"
            ),
        ],
        "nota": estado + (f" · {motivo}" if motivo else ""),
        "pie": f"RCS Web · trabajo {job_id}",
    }


@results_bp.get(
    "/jobs/<job_id>/indicios/sin-cruce/<int:fila>/mapa.png"
)
@login_required
@permiso_requerido("resultados.ver")
def mapa_sin_cruce(job_id: str, fila: int):
    """Mapa de planta y perfil con la referencia y su candidato local."""
    job = _job(job_id)
    if not tiene_permiso(current_user, "trabajos.todos"):
        abort(403)
    workspace = ruta_workspace(job.id)
    datos = indicios.leer_detalle_cruce(workspace)
    eventos = (datos.get("sin_cruce") or {}).get("eventos") or []
    evento = next((item for item in eventos if item.get("fila") == fila), None)
    candidato = (evento or {}).get("candidato") or (
        evento or {}
    ).get("candidato_ampliado")
    if not evento or not candidato:
        abort(404)
    resumen = _resumen_mapa_cruce(job.id, evento, candidato)
    png = mapa_comparacion_cruce(
        workspace,
        evento,
        candidato,
        resumen,
        (
            f"cruce:{job.id}:{fila}:{candidato.get('evento_local')}:"
            f"{candidato.get('fecha_local')}"
        ),
    )
    return send_file(BytesIO(png), mimetype="image/png", max_age=0)


@results_bp.get("/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>/mapa.png")
@login_required
@permiso_requerido("resultados.exportar")
def mapa(job_id: str, tabla: str, opcion: str, fila: int):
    job = _job(job_id)
    if tabla not in TABLAS:
        abort(404)
    if tabla == "excluidos":
        abort(404)
    if opcion not in [clave for clave, _titulo in _opciones(tabla, job)]:
        abort(404)
    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    leido = leer_filas(ruta_workspace(job.id), archivo)
    if leido is None:
        abort(404)
    _columnas, filas = leido
    if fila < 0 or fila >= len(filas):
        abort(404)
    if usuario_restringido(current_user) and not evento_visible(
        filas[fila], current_user
    ):
        abort(403)
    titulo_opcion = next(
        (titulo for clave, titulo in _opciones(tabla, job) if clave == opcion),
        opcion,
    )
    resumen = resumen_mapa(
        tabla,
        f"{TABLAS[tabla]['titulo']} · {titulo_opcion}",
        filas,
        fila,
        archivo,
        job.id,
    )
    png = generar_mapa(
        ruta_workspace(job.id),
        tabla,
        opcion,
        archivo,
        filas,
        fila,
        resumen=resumen,
    )
    return send_file(BytesIO(png), mimetype="image/png", max_age=86400)


@results_bp.get("/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>")
@login_required
@permiso_requerido("catalogos.ver")
def detalle(job_id: str, tabla: str, opcion: str, fila: int):
    job = _job(job_id)
    if tabla != "catalogos" and not tiene_permiso(current_user, "resultados.ver"):
        abort(403)
    if tabla not in TABLAS:
        abort(404)
    if tabla == "excluidos":
        abort(404)
    config = TABLAS[tabla]
    opciones_detalle = _opciones(tabla, job)
    claves = [clave for clave, _titulo in opciones_detalle]
    if opcion not in claves:
        abort(404)

    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    leido = leer_filas(ruta_workspace(job.id), archivo)
    if leido is None:
        abort(404)
    columnas, filas = leido
    if fila < 0 or fila >= len(filas):
        abort(404)

    contexto = construir_detalle(tabla, archivo, filas, fila)
    if usuario_restringido(current_user) and not evento_visible(
        contexto["fila"], current_user
    ):
        abort(403)
    atribucion_publicacion = None
    cambio_preferencia = None
    trabajo_anterior_cambio = None
    if tabla == "catalogos" and fuentes_manifest.es_referencia(opcion):
        atribucion_publicacion = indicios.atribucion_referencia(
            ruta_workspace(job.id), fila
        )
        cambios_trabajo = preference_changes.cambios_de_trabajo(
            job, current_user
        )
        cambio_preferencia = (
            cambios_trabajo.get("por_referencia") or {}
        ).get(str(fila))
        trabajo_anterior_cambio = cambios_trabajo.get("trabajo_anterior")
    revision_estaciones = revisar_fila(
        ruta_workspace(job.id),
        tabla,
        opcion,
        contexto["fila"],
        solo_no_usadas=request.args.get("no_usadas") == "1",
        solo_disponibles=request.args.get("disponibles") == "1",
        radio_km=_numero_param("radio_km"),
        cerca_km=_numero_param("cerca_km", 50.0),
        solo_cercanas=request.args.get("solo_cercanas") == "1",
        ampliado=request.args.get("ampliado") or None,
    )
    if revision_estaciones and revision_estaciones.get("estado") == "ok":
        _anotar_senal(ruta_workspace(job.id), revision_estaciones)
    if revision_estaciones and revision_estaciones.get("puede_consultar"):
        event_id = str(
            (revision_estaciones.get("evento") or {}).get("event_id") or ""
        )
        vista_consulta = availability.vista_clave(
            ampliado=revision_estaciones.get("ampliado") or "",
            radio_km=revision_estaciones.get("radio_mostrar"),
            cerca_km=revision_estaciones.get("cerca_km", 50.0),
            solo_cercanas=revision_estaciones.get("solo_cercanas", False),
            disponibles=revision_estaciones.get("solo_disponibles", False),
            todas=False,
        )
        revision_estaciones["consulta_tarea"] = (
            availability.tarea_en_curso(
                job.id,
                event_id,
                vista=vista_consulta,
            )
            if event_id
            else ""
        )
    respaldo_local = []
    if tabla == "catalogos" and opcion == "eventquery":
        respaldo_local = referencias.soluciones_locales(
            ruta_workspace(job.id),
            fila,
            contexto["fila"].get("Analista probable", ""),
        )
    parametro = PARAMETROS[tabla]
    volver = request.args.get("volver", "")
    if not volver.startswith("/") or volver.startswith("//"):
        volver = url_for(ENDPOINTS[tabla], job_id=job.id, **{parametro: opcion})
    volver_etiqueta = (
        request.args.get("volver_etiqueta", "").strip() or "Volver a la tabla"
    )
    desde_indicios = "/indicios" in volver
    analista_publicado = ""
    if tabla == "no_actualizados":
        analista_publicado = texto_analista_probable(
            indices_atribucion(ruta_workspace(job.id)),
            contexto["fila"].get("fecha_eventquery"),
            contexto["fila"].get("lat_eventquery"),
            contexto["fila"].get("lon_eventquery"),
        )
    puntos = puntos_mapa(
        tabla,
        contexto["fila"],
        opcion,
        contexto.get("grupo"),
        indice=fila,
        analista_publicado=analista_publicado,
    )
    for punto in puntos:
        punto["frontera"] = texto_frontera_coords(punto["lat"], punto["lon"])
    frontera_evento = next(
        (punto["frontera"] for punto in puntos if punto["frontera"] != "—"),
        "—",
    )
    eventos_clasificados, perfil_obj = clasificar_eventos(
        tabla,
        archivo,
        filas,
        fila,
        opcion=opcion,
        analista_publicado=analista_publicado,
    )
    marcar_sospechosos(puntos, eventos_clasificados)
    perfil_datos = perfil_desde_eventos(eventos_clasificados, perfil_obj, opcion, tabla)
    for punto in puntos:
        punto["clave"] = clave_evento(punto)
    for evento in (perfil_datos or {}).get("eventos", []):
        evento["clave"] = clave_evento(evento)
    hay_sospechosos = any(punto.get("sospechoso") for punto in puntos) or any(
        evento.get("sospechoso") for evento in eventos_clasificados
    )
    source_id = fuente_de_fila(tabla, opcion)
    fuente_evento = _fuente_evento(tabla, opcion)
    etiqueta_fuente = (
        etiqueta_mostrada(job, fuente_evento) if fuente_evento else ""
    )
    etiqueta_referencia = etiqueta_mostrada(
        job, fuentes_manifest.referencia().id
    )
    evento_canonico = (revision_estaciones or {}).get("evento") or {}
    if fuente_evento and not evento_canonico.get("event_id"):
        evento_canonico = (
            resolver_evento(
                ruta_workspace(job.id),
                fuente_evento,
                tabla,
                contexto["fila"],
            )
            or {}
        )
    mina_evento = mina_cercana(
        evento_canonico.get("latitude")
        or contexto["fila"].get("lat_local")
        or contexto["fila"].get("Latitud")
        or contexto["fila"].get("latitud"),
        evento_canonico.get("longitude")
        or contexto["fila"].get("lon_local")
        or contexto["fila"].get("Longitud")
        or contexto["fila"].get("longitud"),
        evento_canonico.get("depth_km")
        or contexto["fila"].get("profundidad_km")
        or contexto["fila"].get("Prof.")
        or contexto["fila"].get("prof"),
    )
    if mina_evento and perfil_obj is not None:
        try:
            datos_perfil = proyectar_en_perfil(
                mina_evento.get("lon"), mina_evento.get("lat"), perfil_obj
            )
            if datos_perfil:
                perp, along = datos_perfil
                mina_evento["perp_km"] = round(float(perp), 3)
                mina_evento["along_km"] = round(float(along), 3)
                mina_evento["altitud_km"] = altitud_en_perfil(
                    perfil_obj, along
                )
        except Exception:
            pass
    indicios_evento = None
    preferencia_cruce = None
    revision_solicitud = None
    revision_solicitudes = []
    if source_id and evento_canonico.get("event_id"):
        con_cruce = None
        if tabla == "no_publicados":
            con_cruce = False
        elif tabla == "no_actualizados":
            con_cruce = True
        elif tabla == "catalogos":
            con_cruce = indicios.estado_cruce_eventquery(
                ruta_workspace(job.id), source_id, evento_canonico
            )
        if (
            con_cruce is True
            and tabla == "catalogos"
            and not fuentes_manifest.es_referencia(source_id)
        ):
            preferencia_cruce = indicios.preferencia_cruce_eventquery(
                ruta_workspace(job.id), source_id, evento_canonico
            )
        sospechoso = None
        clasificado_evento = None
        try:
            lat_evento = float(evento_canonico.get("latitude"))
            lon_evento = float(evento_canonico.get("longitude"))
        except (TypeError, ValueError):
            lat_evento = lon_evento = None
        if lat_evento is not None and lon_evento is not None:
            for clasificado in eventos_clasificados:
                try:
                    if (
                        abs(float(clasificado.get("latitud")) - lat_evento) <= 0.01
                        and abs(float(clasificado.get("longitud")) - lon_evento)
                        <= 0.01
                    ):
                        sospechoso = bool(clasificado.get("sospechoso"))
                        clasificado_evento = clasificado
                        break
                except (TypeError, ValueError):
                    continue
        explicacion_sospechoso = ""
        if clasificado_evento:
            partes = []
            if clasificado_evento.get("residuo_km") is not None:
                partes.append(
                    f"residuo al slab {clasificado_evento['residuo_km']:.1f} km"
                )
            if clasificado_evento.get("perp_km") is not None:
                partes.append(
                    f"distancia al slab {clasificado_evento['perp_km']:.1f} km"
                )
            explicacion_sospechoso = "; ".join(partes)
        indicios_evento = indicios.evaluar_desde_canonico(
            ruta_workspace(job.id),
            source_id,
            evento_canonico,
            con_cruce=con_cruce,
            cruce_preferente=(
                preferencia_cruce["preferente"]
                if preferencia_cruce is not None
                else None
            ),
            sospechoso=sospechoso,
            explicacion_sospechoso=explicacion_sospechoso,
            perfil_disponible=perfil_datos is not None,
        )
        revision_solicitud = review.estados_eventos(
            job.id,
            [source_id],
            current_user.id,
            incluir_otros_trabajos=True,
        ).get((source_id, evento_canonico.get("event_id")))
        solicitudes_evento, _solicitudes_fila = (
            review.solicitudes_eventos(
                job.id, [source_id], incluir_otros_trabajos=True
            )
        )
        revision_solicitudes = (
            solicitudes_evento.get(
                (source_id, evento_canonico.get("event_id"))
            )
            or []
        )
    origen_evento = None
    origen_fases_evento = None
    if source_id and evento_canonico.get("event_id"):
        try:
            comparaciones_origenes = origins.leer(
                ruta_workspace(job.id), source_id
            )
            origen_evento = origins.para_fila(
                comparaciones_origenes,
                str(evento_canonico.get("event_id") or ""),
            )
            if origen_evento and origen_evento.get("n_alternativas"):
                origen_fases_evento = origins.detalle_fases_origenes(
                    ruta_workspace(job.id),
                    source_id,
                    str(evento_canonico.get("event_id") or ""),
                )
        except Exception:  # noqa: BLE001 - la extensión es opcional
            origen_evento = None
            origen_fases_evento = None
    if (
        revision_solicitud is None
        and tabla == "catalogos"
        and opcion == fuentes_manifest.referencia().id
    ):
        referencia = fuentes_manifest.referencia()
        evento_publicado = resolver_evento(
            ruta_workspace(job.id),
            referencia.id,
            "catalogos",
            contexto["fila"],
        )
        if evento_publicado is not None:
            revision_solicitud = review.estados_eventos(
                job.id,
                [referencia.id],
                current_user.id,
                incluir_otros_trabajos=True,
            ).get(
                (
                    referencia.id,
                    evento_publicado.get("event_id"),
                )
            )
            solicitudes_evento, _solicitudes_fila = (
                review.solicitudes_eventos(
                    job.id,
                    [referencia.id],
                    incluir_otros_trabajos=True,
                )
            )
            revision_solicitudes = (
                solicitudes_evento.get(
                    (
                        referencia.id,
                        evento_publicado.get("event_id"),
                    )
                )
                or []
            )
    historico_activo = request.args.get("historico") == "1"
    historico = historico_datos(perfil_datos) if historico_activo else None
    leyenda = leyenda_detalle(
        tabla,
        opcion,
        puntos,
        hay_sospechosos,
        superpuestos(puntos)
        or superpuestos(
            (perfil_datos or {}).get("eventos", []), perfil=True
        ),
    )
    mapa_modo = modo_mapa(request.args.get("mapa"))
    url_mapa = url_for(
        "results.mapa",
        job_id=job.id,
        tabla=tabla,
        opcion=opcion,
        fila=fila,
    )
    revision_visible = bool(
        revision_solicitud
        and tiene_permiso(current_user, "revisiones.ver")
        and (
            tiene_permiso(current_user, "trabajos.todos")
            or revision_solicitud.get("asignada_id") == current_user.id
            or revision_solicitud.get("propia")
        )
    )
    coincidencias_otras_fuentes = None
    if tabla == "no_publicados" and source_id:
        otras_fuentes = [
            codigo for codigo in _fuentes_job(job) if codigo != source_id
        ]
        coincidencias_otras_fuentes = no_publicados_service.coincidencias(
            ruta_workspace(job.id),
            source_id,
            contexto["fila"],
            otras_fuentes,
        )
    url_revision = url_for("results.indicios_eventos", job_id=job.id)
    if opcion in _fuentes_job(job):
        url_revision = url_for(
            "results.indicios_eventos", job_id=job.id, fuente=opcion
        )
    urls_web_publicado = []
    urls_vistos = set()

    def _agregar_web_publicado(fecha):
        url = url_catalogo_dia(fecha)
        if not url or url in urls_vistos:
            return
        urls_vistos.add(url)
        urls_web_publicado.append(
            {"url": url, "fecha": str(fecha or "").replace("T", " ")[:10]}
        )

    if tabla == "catalogos" and opcion:
        if fuentes_manifest.es_referencia(opcion):
            _agregar_web_publicado(
                contexto["fila"].get("Fecha_Hora")
                or evento_canonico.get("event_time")
            )
        elif source_id and indicios_evento and indicios_evento.get("cruce_eventquery") is True:
            referencia = indicios.referencia_eventquery(
                ruta_workspace(job.id), source_id, evento_canonico
            )
            _agregar_web_publicado(
                (referencia or {}).get("fecha_eventquery")
                or evento_canonico.get("event_time")
                or contexto["fila"].get("Fecha_Hora")
            )
    elif tabla == "no_actualizados":
        _agregar_web_publicado(
            contexto["fila"].get("fecha_eventquery")
            or contexto["fila"].get("fecha_local")
        )
    elif tabla == "repetidos":
        _agregar_web_publicado(contexto["fila"].get("fecha_hora"))
        for item in contexto.get("grupo") or []:
            _agregar_web_publicado((item.get("fila") or {}).get("fecha_hora"))

    trabajo_url = url_for("jobs.detalle", job_id=job.id)
    volver_es_trabajo = urlsplit(volver).path == urlsplit(trabajo_url).path

    senal_fuente = (
        (revision_estaciones or {}).get("fuente") or source_id or ""
    )
    senal_evento_id = (
        ((revision_estaciones or {}).get("evento") or {}).get("event_id")
        or evento_canonico.get("event_id")
        or ""
    )
    senal_permite = bool(
        senal_fuente and fuentes_manifest.permite_senal(senal_fuente)
    )
    fila_senal = None
    if senal_permite and senal_evento_id:
        try:
            fila_senal = picks_coverage.fila_evento(
                ruta_workspace(job.id), senal_fuente, senal_evento_id
            )
        except Exception:  # noqa: BLE001 - la señal es opcional
            fila_senal = None
    senal_cobertura = bool(
        fila_senal and int(fila_senal.get("total_n") or 0) > 0
    )
    senal_disponible = bool(senal_permite and senal_cobertura)
    if senal_disponible:
        senal_motivo = ""
    elif not senal_permite:
        senal_motivo = (
            "Esta fuente no tiene formas de onda propias para analizar la señal."
        )
    else:
        senal_motivo = (
            "El evento no tiene cobertura de picks para analizar la señal."
        )

    return render_template(
        "results/event.html",
        job=job,
        tabla=tabla,
        tabla_config=config,
        opcion=opcion,
        titulo_opcion=dict(opciones_detalle)[opcion],
        indice_fila=fila,
        columnas=columnas,
        volver=volver,
        volver_etiqueta=volver_etiqueta,
        volver_es_trabajo=volver_es_trabajo,
        desde_indicios=desde_indicios,
        archivo=archivo,
        evento_canonico=evento_canonico,
        etiqueta_fuente=etiqueta_fuente,
        etiqueta_referencia=etiqueta_referencia,
        url_mapa=url_mapa,
        puntos_mapa=puntos,
        perfil_datos=perfil_datos,
        hay_sospechosos=hay_sospechosos,
        historico_activo=historico_activo,
        historico=historico,
        frontera_evento=frontera_evento,
        mina_evento=mina_evento,
        mina_mapa=mina_evento,
        tiene_minas=bool(mina_evento),
        leyenda_mapa=leyenda,
        mapa_modo=mapa_modo,
        titulo_columna=titulo_columna,
        revision_estaciones=revision_estaciones,
        respaldo_local=respaldo_local,
        indicios_evento=indicios_evento,
        preferencia_cruce=preferencia_cruce,
        atribucion_publicacion=atribucion_publicacion,
        cambio_preferencia=cambio_preferencia,
        trabajo_anterior_cambio=trabajo_anterior_cambio,
        origen_evento=origen_evento,
        origen_fases_evento=origen_fases_evento,
        revision_solicitud=revision_solicitud,
        revision_solicitudes=revision_solicitudes,
        revision_visible=revision_visible,
        coincidencias_otras_fuentes=coincidencias_otras_fuentes,
        url_revision=url_revision,
        urls_web_publicado=urls_web_publicado,
        puede_crear_revision=tiene_permiso(current_user, "revisiones.crear"),
        senal_fuente=senal_fuente,
        senal_evento_id=senal_evento_id,
        senal_disponible=senal_disponible,
        senal_motivo=senal_motivo,
        senal_url=url_for("results.analizar_senal_picks", job_id=job.id),
        senal_estado_url=url_for(
            "results.estado_senal_picks",
            job_id=job.id,
            task_id="__TASK__",
        ),
        **contexto,
    )


def _destino_revision(valor: str, defecto: str) -> str:
    valor = str(valor or "").strip()
    if valor.startswith("/") and not valor.startswith("//"):
        return valor
    return defecto


def _evento_publicado(workspace, fecha, lat, lon) -> dict | None:
    referencia = fuentes_manifest.referencia()
    return resolver_evento(
        workspace,
        referencia.id,
        "catalogos",
        {
            "Fecha_Hora": fecha,
            "Latitud": lat,
            "Longitud": lon,
        },
    )


def _objetivo_revision(
    job: Job, tabla: str, opcion: str, fila: int, row: dict
):
    """Determina qué formulario de revisión corresponde a una fila."""
    workspace = ruta_workspace(job.id)
    referencia = fuentes_manifest.referencia()

    if tabla == "catalogos" and opcion == referencia.id:
        evento = resolver_evento(workspace, referencia.id, "catalogos", row)
        if evento is None:
            return None
        indice = evento.get("raw_index")
        return (
            "publicacion",
            {
                "fila": fila if indice is None else indice,
                "evento": evento["event_id"],
            },
        )

    if tabla == "no_actualizados":
        evento = _evento_publicado(
            workspace,
            row.get("fecha_eventquery"),
            row.get("lat_eventquery"),
            row.get("lon_eventquery"),
        )
        if evento is not None and evento.get("raw_index") is not None:
            return (
                "publicacion",
                {
                    "fila": evento["raw_index"],
                    "evento": evento["event_id"],
                },
            )

    if tabla == "repetidos":
        fuente = fuente_de_fila(tabla, opcion)
        if fuente == referencia.id:
            evento = _evento_publicado(
                workspace,
                row.get("fecha_hora"),
                row.get("latitud"),
                row.get("longitud"),
            )
            if evento is None or evento.get("raw_index") is None:
                return None
            return (
                "publicacion",
                {
                    "fila": evento["raw_index"],
                    "evento": evento["event_id"],
                },
            )

    fuente = fuente_de_fila(tabla, opcion)
    if fuente is None:
        return None
    evento = resolver_evento(workspace, fuente, tabla, row)
    if evento is None:
        return None
    return (
        "local",
        {"fuente": fuente, "evento": evento["event_id"]},
    )


@results_bp.get(
    "/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>/revisar"
)
@login_required
@permiso_requerido("revisiones.crear")
def revisar_evento(job_id: str, tabla: str, opcion: str, fila: int):
    """Abre el formulario de revisión adecuado para una fila de resultados."""
    job = _job(job_id)
    if tabla not in TABLAS:
        abort(404)
    if tabla == "catalogos" and not tiene_permiso(
        current_user, "catalogos.ver"
    ):
        abort(403)
    if tabla != "catalogos" and not tiene_permiso(
        current_user, "resultados.ver"
    ):
        abort(403)
    opciones = _opciones(tabla, job)
    if opcion not in [clave for clave, _titulo in opciones]:
        abort(404)
    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    leido = leer_filas(ruta_workspace(job.id), archivo)
    if leido is None:
        abort(404)
    _columnas, filas = leido
    if fila < 0 or fila >= len(filas):
        abort(404)
    row = filas[fila]
    if usuario_restringido(current_user) and not evento_visible(
        row, current_user
    ):
        abort(403)

    defecto = url_for(
        ENDPOINTS[tabla],
        job_id=job.id,
        **{PARAMETROS[tabla]: opcion},
    )
    volver = _destino_revision(request.args.get("volver"), defecto)
    etiqueta = str(
        request.args.get("volver_etiqueta") or "Volver a la tabla"
    ).strip()[:80]
    objetivo = _objetivo_revision(job, tabla, opcion, fila, row)
    if objetivo is None:
        flash(
            "No se pudo determinar el evento que se revisará. "
            "Abra el detalle del evento e intente desde allí.",
            "warning",
        )
        return redirect(volver)

    tipo, datos = objetivo
    if tipo == "publicacion":
        conflictos = review.conflictos(
            job.id,
            fuentes_manifest.referencia().id,
            [datos["evento"]],
            incluir_bandeja=True,
            user_id=current_user.id,
        )
        if conflictos:
            flash(review.texto_conflicto(conflictos[0]), "warning")
            return redirect(volver)
        return redirect(
            url_for(
                "panels.revision_publicacion",
                job_id=job.id,
                fila=datos["fila"],
                volver=volver,
                volver_etiqueta=etiqueta,
            )
        )

    conflictos = review.conflictos(
        job.id,
        datos["fuente"],
        [datos["evento"]],
        incluir_bandeja=True,
        user_id=current_user.id,
    )
    if conflictos:
        flash(review.texto_conflicto(conflictos[0]), "warning")
        return redirect(volver)
    return redirect(
        url_for(
            "panels.revision_local",
            job_id=job.id,
            fuente=datos["fuente"],
            evento=datos["evento"],
            volver=volver,
            volver_etiqueta=etiqueta,
        )
    )


def _numero_param(nombre: str, defecto=None):
    """Parámetro numérico de la URL, o el valor por defecto."""
    valor = request.args.get(nombre, "").strip().replace(",", ".")
    if not valor:
        return defecto
    try:
        return float(valor)
    except ValueError:
        return defecto


def _numero_valor(texto, defecto=None):
    """Convierte un valor de formulario o URL a número."""
    if texto is None:
        return defecto
    limpio = str(texto).strip().replace(",", ".")
    if not limpio:
        return defecto
    try:
        return float(limpio)
    except ValueError:
        return defecto


def _valor_bool(texto) -> bool:
    return str(texto or "").strip().lower() in {
        "1",
        "true",
        "on",
        "si",
        "sí",
    }


def _contexto_fila(job: Job, tabla: str, opcion: str, fila: int) -> dict:
    """Valida la fila de detalle y sus permisos, sin leer las extensiones."""
    if tabla not in TABLAS:
        abort(404)
    claves = [clave for clave, _titulo in _opciones(tabla, job)]
    if opcion not in claves:
        abort(404)
    archivo = _archivo_tabla(tabla, opcion, job)
    if not archivo:
        abort(404)
    leido = leer_filas(ruta_workspace(job.id), archivo)
    if leido is None:
        abort(404)
    _columnas, filas = leido
    if fila < 0 or fila >= len(filas):
        abort(404)
    contexto = construir_detalle(tabla, archivo, filas, fila)
    if usuario_restringido(current_user) and not evento_visible(
        contexto["fila"], current_user
    ):
        abort(403)
    return contexto


def _claras_por_estacion(texto: str) -> dict[str, list[str]]:
    claras: dict[str, list[str]] = {}
    for bloque in str(texto or "").split(";"):
        bloque = bloque.strip()
        if not bloque or not bloque.endswith(")") or "(" not in bloque:
            continue
        etiqueta, bandas = bloque[:-1].rsplit("(", 1)
        etiqueta = etiqueta.strip()
        if not etiqueta:
            continue
        claras[etiqueta] = [
            banda.strip() for banda in bandas.split(",") if banda.strip()
        ]
    return claras


def _etiqueta_estacion_senal(fila: dict) -> str:
    red = str(fila.get("red") or "").strip()
    estacion = str(fila.get("estacion") or "").strip()
    return f"{red}.{estacion}" if red else estacion


def _fases_no_usadas_revision(fila: dict | None) -> list[dict]:
    """Fases no usadas de estaciones que sí aportaron, listas para mostrar."""
    salida = []
    for item in (fila or {}).get("fases_no_usadas") or []:
        if not isinstance(item, dict):
            continue
        red = str(item.get("network") or "").strip()
        estacion = str(item.get("station") or "").strip()
        etiqueta = f"{red}.{estacion}" if red else estacion
        fases = [
            str(fase).strip()
            for fase in item.get("fases") or []
            if str(fase).strip()
        ]
        if not etiqueta or not fases:
            continue
        salida.append(
            {
                "etiqueta": etiqueta,
                "fases": fases,
                "texto": f"{etiqueta} {'/'.join(fases)}",
                "distance_km": item.get("distance_km"),
            }
        )
    return salida


def _anotar_senal(workspace, revision: dict) -> None:
    """Agrega al detalle el estado de señal y el resultado por estación."""
    fuente = str(revision.get("fuente") or "")
    evento = revision.get("evento") or {}
    event_id = str(evento.get("event_id") or "")
    if not fuente or not event_id:
        return
    resultado = picks_signal.resultado_evento(workspace, fuente, event_id)
    estado = (getattr(resultado, "estado", "") or "pendiente")
    senal_n = int(getattr(resultado, "senal_n", 0) or 0)
    estaciones = getattr(resultado, "senal_estaciones", "") or ""
    actualizado = ""
    if resultado is not None and resultado.analizado_en is not None:
        actualizado = picks_signal.iso_utc(resultado.analizado_en)
    claras = _claras_por_estacion(estaciones)
    detalle = getattr(resultado, "detalle", None) or {}
    if not isinstance(detalle, dict):
        detalle = {}
    dudosas = detalle.get("dudosas")
    if not isinstance(dudosas, dict):
        dudosas = {}
    solo_p = detalle.get("solo_p")
    if not isinstance(solo_p, dict):
        solo_p = {}
    solo_s = detalle.get("solo_s")
    if not isinstance(solo_s, dict):
        solo_s = {}
    debiles = detalle.get("debiles")
    if not isinstance(debiles, dict):
        debiles = {}
    labels = detalle.get("candidatas_labels")
    candidatas = (
        {str(label) for label in labels}
        if isinstance(labels, list) and labels
        else None
    )
    limite = int(detalle.get("candidatas") or 0)
    primeras: set[str] = set()
    vistas: set[str] = set()
    for fila in revision.get("sin_arribos") or []:
        etiqueta = _etiqueta_estacion_senal(fila)
        if not etiqueta or etiqueta in vistas:
            continue
        vistas.add(etiqueta)
        if not limite or len(primeras) < limite:
            primeras.add(etiqueta)

    referencia_stream = str(detalle.get("referencia") or "")
    referencia = ""
    if referencia_stream:
        partes = referencia_stream.split(".")
        if len(partes) >= 2:
            referencia = f"{partes[0]}.{partes[1]}"

    def _estado_estacion(etiqueta: str) -> tuple[str, str]:
        if etiqueta in claras:
            return (
                "Clara: " + ", ".join(claras[etiqueta]),
                "text-bg-success",
            )
        if referencia and etiqueta == referencia:
            return "Referencia", "text-bg-info text-dark"
        if etiqueta in solo_p:
            return "Solo P: sin S consistente", "text-bg-warning text-dark"
        if etiqueta in solo_s:
            return "Solo S: sin P consistente", "text-bg-info text-dark"
        if etiqueta in debiles:
            return "Señal débil", "text-bg-secondary"
        if etiqueta in dudosas:
            return (
                str(dudosas[etiqueta].get("senal") or "Señal dudosa"),
                "text-bg-warning text-dark",
            )
        if candidatas is not None and etiqueta not in candidatas:
            return "Fuera del lote", "text-bg-light text-dark"
        if candidatas is None and limite and etiqueta not in primeras:
            return "Fuera del lote", "text-bg-light text-dark"
        if estado == "analizado":
            return "Sin señal clara", "text-bg-secondary"
        if estado == "sin_datos":
            return "Sin datos", "text-bg-warning text-dark"
        if estado == "sin_candidatas":
            return "Sin candidatas", "text-bg-light text-dark"
        return "Pendiente", "text-bg-light text-dark"

    revision["senal"] = {
        "estado": estado,
        "n": senal_n,
        "estaciones": estaciones,
        "solo_p_n": len(detalle.get("solo_p") or {}),
        "solo_s_n": len(detalle.get("solo_s") or {}),
        "debiles_n": len(detalle.get("debiles") or {}),
        "s_verificada": bool(detalle.get("s_verificada")),
        "actualizado": actualizado,
        "claras": claras,
        "dudosas": dudosas,
        "solo_p": solo_p,
        "solo_s": solo_s,
        "debiles": debiles,
        "distancias": detalle.get("distancias") or {},
        "origenes": detalle.get("origenes") or {},
        "referencia": referencia,
        "metricas": detalle.get("metricas") or {},
        "filas": picks_signal.filas_senal(detalle),
        "fases_no_usadas": _fases_no_usadas_revision(
            picks_coverage.fila_evento(workspace, fuente, event_id)
        ),
    }
    columnas = list(revision.get("columnas_sin_arribos") or [])
    if not any(clave == "senal" for clave, _titulo in columnas):
        posicion = next(
            (
                indice
                for indice, (clave, _titulo) in enumerate(columnas)
                if clave == "formas_onda"
            ),
            len(columnas),
        )
        columnas.insert(posicion + 1, ("senal", "Señal"))
        revision["columnas_sin_arribos"] = columnas

    for fila in revision.get("sin_arribos") or []:
        etiqueta = _etiqueta_estacion_senal(fila)
        fila["senal"], fila["_senal_clase"] = _estado_estacion(etiqueta)

    for grupo in revision.get("grupos") or []:
        etiqueta = _etiqueta_estacion_senal(grupo)
        es_referencia = bool(referencia and etiqueta == referencia)
        if not grupo.get("no_usadas") and not es_referencia:
            continue
        grupo["senal"], grupo["_senal_clase"] = _estado_estacion(etiqueta)


def _revision_de_fila(
    job: Job,
    tabla: str,
    opcion: str,
    fila: int,
    *,
    solo_no_usadas: bool = False,
    solo_disponibles: bool = False,
    radio_km: float | None = None,
    cerca_km: float = 50.0,
    solo_cercanas: bool = False,
    ampliado: str | None = None,
) -> dict | None:
    contexto = _contexto_fila(job, tabla, opcion, fila)
    workspace = ruta_workspace(job.id)
    revision = revisar_fila(
        workspace,
        tabla,
        opcion,
        contexto["fila"],
        solo_no_usadas=solo_no_usadas,
        solo_disponibles=solo_disponibles,
        radio_km=radio_km,
        cerca_km=cerca_km,
        solo_cercanas=solo_cercanas,
        ampliado=ampliado,
    )
    if revision and revision.get("estado") == "ok":
        _anotar_senal(workspace, revision)
    return revision


@results_bp.get(
    "/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>/estaciones/<tipo>.csv"
)
@login_required
@permiso_requerido("resultados.exportar")
def estaciones_csv(job_id: str, tabla: str, opcion: str, fila: int, tipo: str):
    """Descarga los arribos o las estaciones sin arribos de un evento."""
    if tipo not in ("arribos", "sin-arribos"):
        abort(404)
    job = _job(job_id)
    revision = _revision_de_fila(
        job,
        tabla,
        opcion,
        fila,
        solo_no_usadas=request.args.get("no_usadas") == "1",
        solo_disponibles=request.args.get("disponibles") == "1",
        radio_km=_numero_param("radio_km"),
        cerca_km=_numero_param("cerca_km", 50.0),
        solo_cercanas=request.args.get("solo_cercanas") == "1",
        ampliado=request.args.get("ampliado") or None,
    )
    if not revision or revision.get("estado") != "ok":
        abort(404)
    if tipo == "sin-arribos" and not revision.get("tiene_sin_arribos"):
        abort(404)

    if tipo == "sin-arribos":
        revision["sin_arribos"] = filas_visibles(
            revision.get("sin_arribos") or [],
            radio_km=revision.get("radio_mostrar"),
            cerca_km=revision.get("cerca_km", 50.0),
            solo_cercanas=revision.get("solo_cercanas", False),
        )

    columnas, datos = filas_para_csv(
        revision, "arribos" if tipo == "arribos" else "sin_arribos"
    )
    if not datos:
        abort(404)

    salida = StringIO()
    salida.write("\ufeff")
    escritor = csv.writer(salida)
    escritor.writerow(columnas)
    escritor.writerows(datos)
    nombre = (
        f"estaciones_{tipo}_{opcion}_{job.inicio14[:8]}_{job.fin14[:8]}.csv"
    )
    registrar(
        "download",
        entity=nombre,
        meta={
            "tabla": tabla,
            "fuente": revision.get("fuente"),
            "filas": len(datos),
        },
    )
    return send_file(
        BytesIO(salida.getvalue().encode("utf-8")),
        mimetype="text/csv",
        as_attachment=True,
        download_name=nombre,
    )


@results_bp.post(
    "/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>"
    "/estaciones/disponibilidad"
)
@login_required
@permiso_requerido("trabajos.crear")
def consultar_estaciones_disponibilidad(
    job_id: str, tabla: str, opcion: str, fila: int
):
    """Encola la consulta de formas de onda del evento."""
    job = _job(job_id)
    radio_km = _numero_valor(request.values.get("radio_km"))
    cerca_km = _numero_valor(request.values.get("cerca_km"), 50.0)
    solo_cercanas = _valor_bool(request.values.get("solo_cercanas"))
    solo_disponibles = _valor_bool(request.values.get("disponibles"))
    ampliado = str(request.values.get("ampliado") or "") or None
    todas = _valor_bool(request.values.get("todas"))
    revision = _revision_de_fila(
        job,
        tabla,
        opcion,
        fila,
        solo_disponibles=solo_disponibles,
        radio_km=radio_km,
        cerca_km=cerca_km,
        solo_cercanas=solo_cercanas,
        ampliado=ampliado,
    )
    if not revision or revision.get("estado") != "ok":
        abort(404)
    if not revision.get("tiene_sin_arribos"):
        abort(404)
    if not revision.get("puede_consultar"):
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "La consulta de formas de onda no está disponible "
                    "en este entorno."
                ),
            }
        ), 503

    filas, total, omitidas = seleccionar_disponibilidad(
        revision.get("sin_arribos") or [],
        radio_km=revision.get("radio_mostrar"),
        cerca_km=revision.get("cerca_km", 50.0),
        solo_cercanas=revision.get("solo_cercanas", False),
        todas=todas,
        max_estaciones=availability.max_estaciones(),
        max_streams=availability.max_streams(),
    )
    if not filas:
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "No hay estaciones visibles para consultar. "
                    "Revise el radio o el filtro Solo cercanas."
                ),
            }
        ), 400

    evento = revision.get("evento") or {}
    event_id = str(evento.get("event_id") or "")
    event_time = str(evento.get("event_time") or "")
    if not event_id or not event_time:
        return jsonify(
            {"estado": "error", "mensaje": "El evento no tiene hora canónica."}
        ), 400

    vista = availability.vista_clave(
        ampliado=ampliado or "",
        radio_km=revision.get("radio_mostrar"),
        cerca_km=revision.get("cerca_km", 50.0),
        solo_cercanas=revision.get("solo_cercanas", False),
        disponibles=solo_disponibles,
        todas=todas,
    )
    existente = availability.tarea_en_curso(
        job.id, event_id, vista=vista
    )
    if existente:
        return jsonify({"estado": "en_curso", "task_id": existente}), 200

    try:
        tarea = consultar_disponibilidad.delay(
            job.id,
            revision.get("fuente"),
            event_id,
            event_time,
            filas,
            vista=vista,
        )
    except Exception:  # noqa: BLE001 - el usuario necesita un mensaje claro
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "No se pudo encolar la consulta de formas de onda. "
                    "Revise el worker y Redis."
                ),
            }
        ), 503

    task_id, creada = availability.registrar_tarea(
        job.id, event_id, tarea.id, vista
    )
    registrar(
        "availability.query",
        entity=job.id,
        meta={
            "tabla": tabla,
            "fuente": revision.get("fuente"),
            "evento": event_id,
            "estaciones": len(filas),
            "total": total,
            "omitidas": omitidas,
            "todas": todas,
            "vista": vista,
        },
    )
    if not creada:
        return jsonify({"estado": "en_curso", "task_id": task_id}), 200
    return jsonify(
        {
            "estado": "encolada",
            "task_id": tarea.id,
            "total": total,
            "consultadas": len(filas),
            "omitidas": omitidas,
            "todas": todas,
        }
    ), 202


@results_bp.get(
    "/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>"
    "/estaciones/disponibilidad/<task_id>"
)
@login_required
@permiso_requerido("trabajos.crear")
def estado_estaciones_disponibilidad(
    job_id: str, tabla: str, opcion: str, fila: int, task_id: str
):
    """Estado de una consulta de disponibilidad encolada."""
    job = _job(job_id)
    _contexto_fila(job, tabla, opcion, fila)
    resultado = celery.AsyncResult(task_id)
    estado = resultado.state
    datos = {"estado": estado}
    if estado == "PROGRESS":
        datos["fase"] = str((resultado.info or {}).get("fase") or "")
    elif estado == "SUCCESS":
        valor = resultado.result or {}
        if isinstance(valor, dict) and valor.get("estado") == "ok":
            datos.update({"estado": "ok", "resultado": valor})
            volver = request.args.get("volver", "")
            if not volver.startswith("/") or volver.startswith("//"):
                volver = url_for(
                    ENDPOINTS[tabla],
                    job_id=job.id,
                    **{PARAMETROS[tabla]: opcion},
                )
            revision = _revision_de_fila(
                job,
                tabla,
                opcion,
                fila,
                solo_no_usadas=request.args.get("no_usadas") == "1",
                solo_disponibles=request.args.get("disponibles") == "1",
                radio_km=_numero_param("radio_km"),
                cerca_km=_numero_param("cerca_km", 50.0),
                solo_cercanas=request.args.get("solo_cercanas") == "1",
                ampliado=request.args.get("ampliado") or None,
            )
            if revision:
                revision["consulta_tarea"] = ""
                datos["html"] = render_template(
                    "results/_estaciones_sin_arribos.html",
                    job=job,
                    tabla=tabla,
                    opcion=opcion,
                    indice_fila=fila,
                    volver=volver,
                    revision_estaciones=revision,
                )
        else:
            datos.update(
                {
                    "estado": "error",
                    "mensaje": str(
                        valor.get("mensaje")
                        if isinstance(valor, dict)
                        else "La consulta no devolvió un resultado válido."
                    ),
                }
            )
    elif estado == "FAILURE":
        datos.update(
            {
                "estado": "error",
                "mensaje": "La consulta de formas de onda falló en el worker.",
            }
        )
    return jsonify(datos)


@results_bp.post(
    "/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>"
    "/estaciones/ampliar"
)
@login_required
@permiso_requerido("trabajos.crear")
def ampliar_estaciones(job_id: str, tabla: str, opcion: str, fila: int):
    """Encola la ampliación del inventario contra la base de SeisComp."""
    job = _job(job_id)
    revision = _revision_de_fila(job, tabla, opcion, fila)
    if not revision or revision.get("estado") != "ok":
        abort(404)
    if not revision.get("tiene_sin_arribos"):
        abort(404)
    if not amplification.configurada():
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "La base de SeisComp no está configurada en este entorno."
                ),
            }
        ), 503

    evento = revision.get("evento") or {}
    event_id = str(evento.get("event_id") or "")
    id_origen = str(evento.get("origin_id") or "")
    base = str(evento.get("database") or "") or os.environ.get(
        "SEISCOMP_DB_NAME", "seiscomp2"
    )
    event_time = str(evento.get("event_time") or "")
    latitud = evento.get("latitude")
    longitud = evento.get("longitude")
    if (
        not event_id
        or not event_time
        or latitud is None
        or longitud is None
    ):
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "El evento no tiene la hora o las coordenadas necesarias "
                    "para ampliar."
                ),
            }
        ), 400

    sin_limite = str(request.values.get("sin_limite") or "").lower() in {
        "1",
        "true",
        "on",
        "si",
        "sí",
    }
    texto_radio = str(request.values.get("radio_km") or "").strip()
    try:
        radio = float(texto_radio.replace(",", ".")) if texto_radio else None
    except ValueError:
        radio = None
    if not sin_limite and (radio is None or radio <= 0):
        return jsonify(
            {
                "estado": "error",
                "mensaje": "Indique un radio válido o marque Sin límite.",
            }
        ), 400
    if sin_limite:
        radio = None

    clave = amplification.clave_radio(radio)
    existente = amplification.tarea_en_curso(job.id, event_id, clave)
    if existente:
        return jsonify(
            {"estado": "en_curso", "task_id": existente, "clave": clave}
        ), 200

    picadas = [
        [grupo.get("red", ""), grupo.get("estacion", "")]
        for grupo in revision.get("grupos", [])
    ]
    try:
        tarea = ampliar_sin_arribos.delay(
            job.id,
            revision.get("fuente"),
            event_id,
            base,
            id_origen,
            event_time,
            float(latitud),
            float(longitud),
            picadas,
            radio,
        )
    except Exception:  # noqa: BLE001 - el usuario necesita un mensaje claro
        return jsonify(
            {
                "estado": "error",
                "mensaje": (
                    "No se pudo encolar la ampliación. Revise el worker y Redis."
                ),
            }
        ), 503

    task_id, creada = amplification.registrar_tarea(
        job.id, event_id, clave, tarea.id
    )
    registrar(
        "availability.amplify",
        entity=job.id,
        meta={
            "tabla": tabla,
            "fuente": revision.get("fuente"),
            "evento": event_id,
            "radio": radio,
            "sin_limite": sin_limite,
            "clave": clave,
        },
    )
    if not creada:
        return jsonify(
            {"estado": "en_curso", "task_id": task_id, "clave": clave}
        ), 200
    return jsonify(
        {"estado": "encolada", "task_id": tarea.id, "clave": clave}
    ), 202


@results_bp.get(
    "/jobs/<job_id>/resultados/<tabla>/<opcion>/<int:fila>"
    "/estaciones/ampliar/<task_id>"
)
@login_required
@permiso_requerido("trabajos.crear")
def estado_ampliacion(
    job_id: str, tabla: str, opcion: str, fila: int, task_id: str
):
    """Estado de una ampliación encolada."""
    job = _job(job_id)
    _contexto_fila(job, tabla, opcion, fila)
    resultado = celery.AsyncResult(task_id)
    estado = resultado.state
    datos = {"estado": estado}
    if estado == "PROGRESS":
        datos["fase"] = str((resultado.info or {}).get("fase") or "")
    elif estado == "SUCCESS":
        valor = resultado.result or {}
        if isinstance(valor, dict) and valor.get("estado") == "ok":
            volver = request.args.get("volver", "")
            if not volver.startswith("/") or volver.startswith("//"):
                volver = url_for(
                    ENDPOINTS[tabla],
                    job_id=job.id,
                    **{PARAMETROS[tabla]: opcion},
                )
            url = url_for(
                "results.detalle",
                job_id=job.id,
                tabla=tabla,
                opcion=opcion,
                fila=fila,
                volver=volver,
                ampliado=valor.get("clave"),
            )
            datos.update(
                {
                    "estado": "ok",
                    "url": url,
                    "clave": valor.get("clave", ""),
                    "filas": valor.get("filas", 0),
                }
            )
        else:
            datos.update(
                {
                    "estado": "error",
                    "mensaje": str(
                        valor.get("mensaje")
                        if isinstance(valor, dict)
                        else "La ampliación no devolvió un resultado válido."
                    ),
                }
            )
    elif estado == "FAILURE":
        datos.update(
            {
                "estado": "error",
                "mensaje": "La ampliación contra la base falló en el worker.",
            }
        )
    return jsonify(datos)
