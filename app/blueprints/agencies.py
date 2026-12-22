"""Comparación del catálogo de referencia con agencias externas."""

from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
    send_file,
)
from flask_login import current_user, login_required

from tasks.agencies import comparar_agencias as comparar_agencias_task
from tasks.celery_app import celery

from ..domain.catalogs import canonical
from ..domain.catalogs import manifest as fuentes_manifest
from ..extensions import db
from ..models import Job
from ..security import permiso_requerido, puede_ver_trabajo, tiene_permiso
from ..services import agencies, plots
from ..services.workspace import ruta_workspace

agencies_bp = Blueprint("agencies", __name__)


def _job(job_id: str) -> Job:
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    if not puede_ver_trabajo(job, current_user):
        abort(403)
    return job


def _aware(valor: datetime | None) -> datetime | None:
    if valor is None:
        return None
    if valor.tzinfo is None:
        return valor.replace(tzinfo=UTC)
    return valor.astimezone(UTC)


def _fecha_formulario(texto) -> datetime | None:
    limpio = str(texto or "").strip().replace(" ", "T")
    if not limpio:
        return None
    if len(limpio) == 16:
        limpio += ":00"
    try:
        valor = datetime.fromisoformat(limpio)
    except ValueError:
        return None
    return _aware(valor)


def _texto_formulario(valor: datetime | None) -> str:
    valor = _aware(valor)
    return valor.strftime("%Y-%m-%dT%H:%M") if valor else ""


def _etiqueta_referencia(job: Job, referencia: str) -> str:
    for source in job.sources:
        if source.kind == referencia:
            return source.alias_mostrado
    return fuentes_manifest.etiqueta(referencia)


def _referencias_disponibles(job: Job, workspace: Path) -> list[tuple[str, str]]:
    opciones = []
    for fuente in fuentes_manifest.fuentes():
        if canonical.ruta_canonica(workspace, fuente.id).is_file():
            opciones.append((fuente.id, _etiqueta_referencia(job, fuente.id)))
    opciones.sort(
        key=lambda item: (
            0 if item[0] == fuentes_manifest.referencia().id else 1,
            item[1].lower(),
        )
    )
    return opciones


def _periodo_inicial(
    job: Job,
    workspace: Path,
    referencia: str,
    resumen: dict | None,
) -> tuple[datetime | None, datetime | None]:
    periodo = (resumen or {}).get("periodo") or {}
    desde = _fecha_formulario(periodo.get("desde"))
    hasta = _fecha_formulario(periodo.get("hasta"))
    if desde is not None and hasta is not None:
        return desde, hasta
    desde = _aware(job.period_start)
    hasta = _aware(job.period_end)
    if desde is not None and hasta is not None:
        return desde, hasta
    if referencia:
        sugerido = agencies.periodo_eventos(workspace, referencia)
        if sugerido is not None:
            return sugerido
    return desde, hasta


def _texto_numero(valor, decimales: int = 1) -> str:
    if valor is None or valor == "":
        return "—"
    try:
        return f"{float(valor):.{decimales}f}"
    except (TypeError, ValueError):
        return "—"


def _detalle_vista(detalle: dict) -> dict:
    return {
        **detalle,
        "dt_seg_texto": _texto_numero(detalle.get("dt_seg"), 1),
        "dist_km_texto": _texto_numero(detalle.get("dist_km"), 1),
        "dprof_texto": _texto_numero(detalle.get("dprof"), 1),
        "dmag_texto": _texto_numero(detalle.get("dmag"), 1),
        "prof_texto": _texto_numero(detalle.get("prof"), 1),
        "magnitud_texto": _texto_numero(detalle.get("magnitud"), 1),
    }


def _numero_flag(valor) -> float | None:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _fila_vista(fila: dict) -> dict:
    tipo_ref = str(fila.get("tipo_mag") or "").strip().casefold()
    detalle = []
    for item in fila.get("agencias") or []:
        vista = _detalle_vista(item)
        dt = _numero_flag(vista.get("dt_seg"))
        dist = _numero_flag(vista.get("dist_km"))
        dprof = _numero_flag(vista.get("dprof"))
        dmag = _numero_flag(vista.get("dmag"))
        tipo_ag = str(vista.get("tipo_mag") or "").strip().casefold()
        flag_tiempo = (
            bool(vista.get("flag_tiempo"))
            if "flag_tiempo" in vista
            else dt is not None and dt > agencies.UMBRAL_TIEMPO_FLAG
        )
        flag_dist = (
            bool(vista.get("flag_dist"))
            if "flag_dist" in vista
            else dist is not None and dist > agencies.UMBRAL_DISTANCIA_FLAG
        )
        flag_prof = (
            bool(vista.get("flag_prof"))
            if "flag_prof" in vista
            else dprof is not None and dprof > agencies.UMBRAL_PROF_FLAG
        )
        flag_mag = (
            bool(vista.get("flag_mag"))
            if "flag_mag" in vista
            else dmag is not None and dmag > agencies.TOL_MAG
        )
        flag_tipo_mag = bool(
            tipo_ref and tipo_ag and tipo_ref != tipo_ag
        )
        marcas = []
        if flag_tiempo:
            marcas.append("time")
        if flag_dist:
            marcas.append("dist")
        if flag_prof:
            marcas.append("prof")
        if flag_mag:
            marcas.append("mag")
        if flag_tipo_mag:
            marcas.append("type")
        vista.update(
            {
                "flag_tiempo": flag_tiempo,
                "flag_dist": flag_dist,
                "flag_prof": flag_prof,
                "flag_mag": flag_mag,
                "flag_tipo_mag": flag_tipo_mag,
                "flags": "-".join(marcas) + ("-" if marcas else ""),
            }
        )
        detalle.append(vista)
    fuera_tiempo = [
        item["agencia"]
        for item in detalle
        if item.get("flag_tiempo") and item.get("agencia")
    ]
    fuera_dist = [
        item["agencia"]
        for item in detalle
        if item.get("flag_dist") and item.get("agencia")
    ]
    fuera_prof = [
        item["agencia"]
        for item in detalle
        if item.get("flag_prof") and item.get("agencia")
    ]
    fuera_mag = [
        item["agencia"]
        for item in detalle
        if item.get("flag_mag") and item.get("agencia")
    ]
    fuera_tipo_mag = [
        item["agencia"]
        for item in detalle
        if item.get("flag_tipo_mag") and item.get("agencia")
    ]
    return {
        **fila,
        "latitud_texto": _texto_numero(fila.get("latitud"), 3),
        "longitud_texto": _texto_numero(fila.get("longitud"), 3),
        "prof_texto": _texto_numero(
            fila.get("profundidad_km", fila.get("prof")), 1
        ),
        "magnitud_texto": _texto_numero(fila.get("magnitud"), 1),
        "dist_max_texto": _texto_numero(fila.get("dist_max_km"), 1),
        "agencias_detalle": detalle,
        "agencias_fuera_tiempo": fuera_tiempo,
        "agencias_fuera_dist": fuera_dist,
        "agencias_fuera_prof": fuera_prof,
        "agencias_fuera_mag": fuera_mag,
        "agencias_fuera_tipo_mag": fuera_tipo_mag,
        "tiene_fuera_rango": bool(
            fuera_tiempo
            or fuera_dist
            or fuera_prof
            or fuera_mag
            or fuera_tipo_mag
        ),
    }


def _vista_resultado(resultado: dict) -> dict:
    comparacion = resultado.get("comparacion") or []
    sin_contraparte = resultado.get("sin_contraparte") or []
    return {
        "comparacion": [_fila_vista(fila) for fila in comparacion[: agencies.MAX_FILAS]],
        "comparacion_total": len(comparacion),
        "sin_contraparte": [
            _fila_vista(fila) for fila in sin_contraparte[: agencies.MAX_FILAS]
        ],
        "sin_contraparte_total": len(sin_contraparte),
        "truncado": max(
            0,
            len(comparacion) - agencies.MAX_FILAS,
        )
        + max(0, len(sin_contraparte) - agencies.MAX_FILAS),
        "cobertura": resultado.get("cobertura") or {},
    }


@agencies_bp.get("/jobs/<job_id>/agencias")
@login_required
@permiso_requerido("resultados.ver")
def index(job_id: str):
    job = _job(job_id)
    workspace = ruta_workspace(job.id)
    referencias = _referencias_disponibles(job, workspace)
    resultado = agencies.leer_resultado(workspace)
    resumen = agencies.leer_resumen(workspace)
    estado = agencies.leer_estado(workspace)
    referencia_guardada = (resumen or {}).get("referencia") or ""
    ids = {codigo for codigo, _etiqueta in referencias}
    if referencia_guardada in ids:
        referencia = referencia_guardada
    elif fuentes_manifest.referencia().id in ids:
        referencia = fuentes_manifest.referencia().id
    else:
        referencia = referencias[0][0] if referencias else ""
    desde, hasta = _periodo_inicial(job, workspace, referencia, resumen)
    minmag = ((resumen or {}).get("periodo") or {}).get("minmag")
    agencias_guardadas = (resumen or {}).get("agencias") or list(agencies.AGENCIAS)
    agencias_seleccionadas = [
        agencia for agencia in agencias_guardadas if agencia in agencies.AGENCIAS
    ] or list(agencies.AGENCIAS)
    vista = _vista_resultado(resultado) if resultado else None
    return render_template(
        "results/agencias.html",
        job=job,
        referencias=referencias,
        referencia=referencia,
        referencia_etiqueta=(
            _etiqueta_referencia(job, referencia) if referencia else ""
        ),
        agencias_disponibles=list(agencies.AGENCIAS),
        agencias_seleccionadas=agencias_seleccionadas,
        desde=_texto_formulario(desde),
        hasta=_texto_formulario(hasta),
        minmag=4.0 if minmag is None else minmag,
        resultado=vista,
        resumen=resumen,
        estado=estado,
        max_filas=agencies.MAX_FILAS,
        puede_ejecutar=tiene_permiso(current_user, "trabajos.crear"),
        puede_descargar=tiene_permiso(current_user, "resultados.exportar"),
    )


def _datos_formulario() -> dict:
    if request.is_json:
        return request.get_json(silent=True) or {}
    return request.form


def _agencias_formulario(datos) -> list[str]:
    if request.is_json:
        valor = datos.get("agencias")
        if isinstance(valor, str):
            return [valor]
        return list(valor or [])
    return datos.getlist("agencias")


@agencies_bp.post("/jobs/<job_id>/agencias/comparar")
@login_required
@permiso_requerido("trabajos.crear")
def comparar(job_id: str):
    job = _job(job_id)
    if job.status != "done":
        return jsonify(
            {
                "estado": "error",
                "mensaje": "El trabajo debe estar terminado para comparar agencias.",
            }
        ), 400
    workspace = ruta_workspace(job.id)
    referencias = {codigo for codigo, _etiqueta in _referencias_disponibles(job, workspace)}
    datos = _datos_formulario()
    referencia = str(datos.get("referencia") or "").strip()
    if referencia not in referencias:
        return jsonify(
            {"estado": "error", "mensaje": "El catálogo de referencia no está disponible."}
        ), 400
    agencias = [
        str(agencia).strip()
        for agencia in _agencias_formulario(datos)
        if str(agencia).strip() in agencies.AGENCIAS
    ]
    if not agencias:
        return jsonify(
            {"estado": "error", "mensaje": "Elija al menos una agencia."}
        ), 400
    try:
        minmag = float(str(datos.get("minmag") or "4.0").replace(",", "."))
    except ValueError:
        return jsonify(
            {"estado": "error", "mensaje": "La magnitud mínima no es un número."}
        ), 400
    if minmag < 0:
        return jsonify(
            {"estado": "error", "mensaje": "La magnitud mínima no puede ser negativa."}
        ), 400
    desde_texto = str(datos.get("desde") or "").strip()
    hasta_texto = str(datos.get("hasta") or "").strip()
    desde = _fecha_formulario(desde_texto)
    hasta = _fecha_formulario(hasta_texto)
    if (desde_texto and desde is None) or (hasta_texto and hasta is None):
        return jsonify(
            {
                "estado": "error",
                "mensaje": "La fecha u hora del período no es válida.",
            }
        ), 400
    if desde is None or hasta is None:
        desde_periodo, hasta_periodo = _periodo_inicial(
            job, workspace, referencia, None
        )
        if desde is None:
            desde = desde_periodo
        if hasta is None:
            hasta = hasta_periodo
    if desde is None or hasta is None:
        return jsonify(
            {"estado": "error", "mensaje": "Indique el período de la comparación."}
        ), 400
    if desde >= hasta:
        return jsonify(
            {"estado": "error", "mensaje": "«Desde» debe ser anterior a «Hasta»."}
        ), 400
    etiqueta = _etiqueta_referencia(job, referencia)
    try:
        tarea = comparar_agencias_task.delay(
            job.id,
            referencia,
            agencias,
            desde.isoformat(),
            hasta.isoformat(),
            minmag,
            etiqueta,
        )
    except Exception:  # noqa: BLE001 - el usuario necesita un mensaje claro
        current_app.logger.exception("No se pudo encolar la comparación de agencias")
        return jsonify(
            {
                "estado": "error",
                "mensaje": "No se pudo encolar la comparación. Intente más tarde.",
            }
        ), 503
    return jsonify({"estado": "encolado", "task_id": tarea.id})


@agencies_bp.get("/jobs/<job_id>/agencias/estado/<task_id>")
@login_required
@permiso_requerido("resultados.ver")
def estado(job_id: str, task_id: str):
    job = _job(job_id)
    resultado = celery.AsyncResult(task_id)
    estado_tarea = resultado.state
    datos = {"estado": estado_tarea}
    if estado_tarea == "PROGRESS":
        info = resultado.info or {}
        datos["fase"] = str(info.get("fase") or "")
        datos["fraccion"] = float(info.get("fraccion") or 0.0)
    elif estado_tarea == "SUCCESS":
        valor = resultado.result or {}
        if isinstance(valor, dict) and valor.get("estado") == "ok":
            datos.update({"estado": "ok", "resumen": valor.get("resumen")})
        else:
            datos.update(
                {
                    "estado": "error",
                    "mensaje": str(
                        valor.get("mensaje")
                        if isinstance(valor, dict)
                        else "La comparación no devolvió un resultado válido."
                    ),
                }
            )
    elif estado_tarea == "FAILURE":
        datos.update(
            {
                "estado": "error",
                "mensaje": "La comparación falló en el worker.",
            }
        )
    elif estado_tarea in ("PENDING", "RETRY"):
        guardado = agencies.leer_estado(ruta_workspace(job.id))
        if guardado.get("task_id") == task_id:
            if guardado.get("estado") == "ok":
                datos.update({"estado": "ok", "resumen": guardado.get("resumen")})
            elif guardado.get("estado") == "error":
                datos.update(
                    {"estado": "error", "mensaje": guardado.get("mensaje", "")}
                )
            else:
                datos.update(
                    {"estado": "PROGRESS", "fase": "En cola…", "fraccion": 0.0}
                )
        else:
            datos.update(
                {"estado": "PROGRESS", "fase": "En cola…", "fraccion": 0.0}
            )
    return jsonify(datos)


def _fuente_mapa(resultado: dict, vista: str) -> str:
    if vista == "comparacion":
        return (resultado.get("resumen") or {}).get("referencia") or "eventquery"
    return "agencia"


def _resumen_mapa(
    job: Job,
    resultado: dict,
    vista: str,
    fila: dict | None,
    alcance: str | None = None,
) -> dict:
    resumen = resultado.get("resumen") or {}
    if fila is not None:
        titulo = (
            "Comparación con agencias"
            if vista == "comparacion"
            else "Agencias sin contraparte"
        )
        coords = (
            f"{fila.get('latitud_texto', '')}, "
            f"{fila.get('longitud_texto', '')}"
        )
        etiqueta_coords = (
            "Referencia" if vista == "comparacion" else "Evento"
        )
        subtitulo = [
            f"{fila.get('fecha_hora', '')} · {fila.get('agencias_texto', '')}",
            f"{etiqueta_coords}: {coords}",
        ]
        if vista == "comparacion":
            filas = [
                (
                    f"{detalle.get('agencia')} · "
                    f"Δt {_texto_numero(detalle.get('dt_seg'), 1)} s · "
                    f"dist {_texto_numero(detalle.get('dist_km'), 1)} km · "
                    f"Δmag {_texto_numero(detalle.get('dmag'), 1)}"
                )
                for detalle in fila.get("agencias_detalle") or []
            ]
        else:
            filas = [
                (
                    f"{detalle.get('agencia')} · {detalle.get('fecha_hora')} · "
                    f"prof {detalle.get('prof_texto')} km · "
                    f"mag {detalle.get('magnitud_texto')}"
                )
                for detalle in fila.get("agencias_detalle") or []
            ]
    else:
        titulo = (
            "Comparación con agencias"
            if vista == "comparacion"
            else "Agencias sin contraparte"
        )
        periodo = resumen.get("periodo") or {}
        subtitulo = [
            f"{resumen.get('referencia_etiqueta', '')} · "
            f"{periodo.get('desde', '')} → {periodo.get('hasta', '')} UTC"
        ]
        filas = [
            (
                f"{resumen.get('eventos_referencia', 0)} eventos de referencia · "
                f"{resumen.get('con_contraparte', 0)} con contraparte · "
                f"{resumen.get('sin_contraparte', 0)} sin contraparte"
            )
        ]
    nota = "Fuente: EMSC, USGS y GFZ. Asociación |Δt| ≤ 6 s y ≤ 75 km."
    if alcance == "regional":
        nota += " Vista regional con 2° de contexto."
    elif alcance == "detalle":
        nota += " Vista de detalle."
    return {
        "titulo": titulo,
        "subtitulo": subtitulo,
        "filas": filas,
        "nota": nota,
        "pie": f"RCS Web · trabajo {job.id}",
    }


@agencies_bp.get("/jobs/<job_id>/agencias/mapa.png")
@login_required
@permiso_requerido("resultados.ver")
def mapa(job_id: str):
    job = _job(job_id)
    workspace = ruta_workspace(job.id)
    resultado = agencies.leer_resultado(workspace)
    if resultado is None:
        abort(404)
    vista = request.args.get("vista", "comparacion")
    if vista not in ("comparacion", "sin_contraparte"):
        abort(404)
    eventos = agencies.eventos_mapa(resultado, vista)
    if not eventos:
        abort(404)
    fuente = _fuente_mapa(resultado, vista)
    resumen = _resumen_mapa(job, resultado, vista, None)
    extent = plots.extent_eventos_mapa(eventos)
    cache = (
        f"agencias:v6:{job.id}:{vista}:"
        f"{(resultado.get('resumen') or {}).get('generado', '')}:"
        f"{len(eventos)}"
    )
    png = plots.generar_mapa_grupo(
        workspace,
        eventos,
        fuente,
        resumen,
        cache,
        modo="planta",
        sospechosos=False,
        extent=extent,
        localidades=False,
        diferencias=False,
        titulos=False,
    )
    return send_file(BytesIO(png), mimetype="image/png", max_age=0)


@agencies_bp.get("/jobs/<job_id>/agencias/mapa/<int:fila>.png")
@login_required
@permiso_requerido("resultados.ver")
def mapa_fila(job_id: str, fila: int):
    job = _job(job_id)
    workspace = ruta_workspace(job.id)
    resultado = agencies.leer_resultado(workspace)
    if resultado is None:
        abort(404)
    vista = request.args.get("vista", "comparacion")
    if vista not in ("comparacion", "sin_contraparte"):
        abort(404)
    alcance = request.args.get("alcance", "regional")
    if alcance not in ("regional", "detalle"):
        abort(404)
    datos = resultado.get(
        "comparacion" if vista == "comparacion" else "sin_contraparte"
    ) or []
    seleccionada = next(
        (item for item in datos if int(item.get("fila", -1)) == fila),
        None,
    )
    if seleccionada is None:
        abort(404)
    eventos = agencies.eventos_mapa(resultado, vista, fila)
    if not eventos:
        abort(404)
    fuente = _fuente_mapa(resultado, vista)
    vista_fila = _fila_vista(seleccionada)
    resumen = _resumen_mapa(job, resultado, vista, vista_fila, alcance=alcance)
    contexto = None
    contexto_margen = None
    if alcance == "regional":
        try:
            contexto = (
                float(seleccionada["latitud"]),
                float(seleccionada["longitud"]),
            )
            contexto_margen = plots.MARGEN_CONTEXTO_AGENCIAS
        except (KeyError, TypeError, ValueError):
            contexto = None
            contexto_margen = None
    cache = (
        f"agencias:v6:{job.id}:{vista}:{fila}:{alcance}:"
        f"{(resultado.get('resumen') or {}).get('generado', '')}"
    )
    png = plots.generar_mapa_grupo(
        workspace,
        eventos,
        fuente,
        resumen,
        cache,
        modo="auto",
        sospechosos=False,
        contexto=contexto,
        contexto_margen=contexto_margen,
        localidades=False,
        diferencias=True,
        titulos=True,
    )
    return send_file(BytesIO(png), mimetype="image/png", max_age=0)


_DESCARGAS = {
    "comparacion": "comparacion_agencias.csv",
    "larga": "comparacion_agencias_larga.csv",
    "sin_contraparte": "agencias_sin_contraparte.csv",
    "sin_contraparte_listado": "agencias_sin_contraparte_listado.csv",
    "cobertura": "cobertura_agencias.csv",
}


@agencies_bp.get("/jobs/<job_id>/agencias/descargar/<tipo>.csv")
@login_required
@permiso_requerido("resultados.exportar")
def descargar(job_id: str, tipo: str):
    job = _job(job_id)
    nombre = _DESCARGAS.get(tipo)
    if not nombre:
        abort(404)
    ruta = agencies.csv_disponible(ruta_workspace(job.id), nombre)
    if ruta is None:
        abort(404)
    return send_file(
        ruta,
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"{job.id[:8]}_{nombre}",
        max_age=0,
    )
