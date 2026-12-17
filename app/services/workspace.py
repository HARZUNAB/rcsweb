"""Preparación y limpieza del workspace de cada trabajo.

El pipeline del proyecto base resuelve todas sus rutas relativas contra el
directorio de ejecución (``rutas.py``). Por eso cada trabajo vive en su propio
directorio y los scripts se ejecutan con ``cwd`` ahí dentro.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from flask import current_app
from werkzeug.utils import secure_filename

from ..models import Job
from .sources import nombre_archivo

SUBDIRECTORIOS = (
    "inputs",
    "datos",
    "informes",
    "analistas",
    "trabajo",
    "ploteo",
    "descargas",
    "resultados",
    "plots",
    "logs",
)

# Insumos del proyecto base que el pipeline lee desde el CWD. Se enlazan en
# solo lectura; no se copian (hay archivos de cientos de MB).
INSUMOS = (
    "grillas",
    "plantillas",
    "base_2018_2026.dat",
    "base_2018_2026.csv",
    "localidades.csv",
    "NE2_LR_LC_SR_W_DR.tif",
    "relieve_chile.tif",
)

# Directorios que produce el pipeline. Se borran antes de regenerar un
# trabajo; las entradas y los insumos se conservan.
GENERADOS = (
    "datos",
    "informes",
    "analistas",
    "trabajo",
    "ploteo",
    "descargas",
    "resultados",
    "plots",
    "logs",
    "paneles",
)


def limpiar_generados(workspace: Path) -> None:
    """Borra los resultados derivados y conserva las entradas del trabajo."""
    for nombre in GENERADOS:
        ruta = workspace / nombre
        if ruta.is_symlink() or ruta.is_file():
            ruta.unlink(missing_ok=True)
        elif ruta.is_dir():
            shutil.rmtree(ruta)


def ruta_workspace(job_id: str) -> Path:
    raiz = Path(current_app.config["WORKSPACE_ROOT"]).resolve()
    return raiz / str(job_id)


def ruta_solicitud(request_id: str) -> Path:
    raiz = Path(current_app.config["WORKSPACE_ROOT"]).resolve()
    return raiz / "solicitudes" / str(request_id)


def crear_workspace(job_id: str) -> Path:
    workspace = ruta_workspace(job_id)
    for nombre in SUBDIRECTORIOS:
        (workspace / nombre).mkdir(parents=True, exist_ok=True)
    return workspace


def nombre_canonico(kind: str, inicio14: str, fin14: str) -> str:
    return nombre_archivo(kind, inicio14, fin14)


def nombre_entrada(kind: str, nombre_original: str) -> str:
    """Nombre seguro dentro de ``inputs/``, con el tipo como prefijo."""
    limpio = secure_filename(nombre_original) or "archivo"
    return f"{kind}__{limpio}"


def guardar_archivo(file_storage, destino: Path) -> tuple[int, str]:
    """Guarda el upload en streaming y devuelve (tamaño, sha256)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    tamano = 0
    with destino.open("wb") as salida:
        while True:
            bloque = file_storage.stream.read(1024 * 1024)
            if not bloque:
                break
            salida.write(bloque)
            digest.update(bloque)
            tamano += len(bloque)
    return tamano, digest.hexdigest()


def guardar_archivo_limitado(
    file_storage, destino: Path, max_bytes: int
) -> tuple[int, str]:
    """Como ``guardar_archivo`` pero corta si supera ``max_bytes``."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    tamano = 0
    try:
        with destino.open("wb") as salida:
            while True:
                bloque = file_storage.stream.read(1024 * 1024)
                if not bloque:
                    break
                tamano += len(bloque)
                if tamano > max_bytes:
                    raise ValueError(
                        "El archivo supera el tamaño máximo permitido."
                    )
                salida.write(bloque)
                digest.update(bloque)
    except Exception:
        destino.unlink(missing_ok=True)
        raise
    return tamano, digest.hexdigest()


def enlazar_insumos(workspace: Path) -> None:
    """Crea symlinks a los insumos del core incorporado."""
    core_data = Path(current_app.config["RCS_CORE_DATA"])
    for nombre in INSUMOS:
        origen = core_data / nombre
        destino = workspace / nombre
        if not origen.exists() or destino.exists():
            continue
        try:
            destino.symlink_to(origen)
        except OSError:
            # Sin permiso o sin symlinks: se sigue; los pasos que lo necesiten
            # fallarán con un mensaje claro.
            continue


def preparar_entradas(job: Job) -> Path:
    """Copia los uploads a los nombres canónicos y enlaza los insumos."""
    workspace = crear_workspace(job.id)
    formatos = {source.kind: source.format_efectivo for source in job.sources}
    from ..domain.catalogs import manifest as fuentes_manifest
    from ..domain.catalogs.registry import adaptador as obtener_adaptador

    referencia = fuentes_manifest.referencia().id
    for archivo in job.files:
        destino = workspace / archivo.stored_name
        if not destino.is_file():
            continue
        formato = formatos.get(archivo.kind, archivo.kind)
        canonico = nombre_canonico(formato, job.inicio14, job.fin14)
        objetivo = workspace / canonico
        if not objetivo.exists():
            shutil.copy2(destino, objetivo)
        _traer_extensiones(
            job, workspace, archivo.kind, formato, referencia, obtener_adaptador
        )
    enlazar_insumos(workspace)
    return workspace


def _traer_extensiones(
    job: Job,
    workspace: Path,
    kind: str,
    formato: str,
    referencia: str,
    obtener_adaptador,
) -> None:
    """Copia las extensiones disponibles junto a la entrada canónica.

    En solicitudes SSH los archivos ``_fases.csv`` y ``_no_picadas.csv`` viven
    en ``solicitudes/<id>/files``. En cargas manuales históricas solo existen si
    el usuario los dejó junto al archivo principal. Si no están, el trabajo
    sigue: la app mostrará «no evaluable» en la revisión de estaciones.
    """
    try:
        adapter = obtener_adaptador(formato)
        extensiones = adapter.extensiones(job, referencia)
    except (ValueError, AttributeError):
        return
    for relativa in extensiones.values():
        objetivo = workspace / relativa
        if objetivo.is_file():
            continue
        nombre = Path(relativa).name
        candidatos = [workspace / "inputs" / f"{kind}__{nombre}"]
        if job.catalog_request_id:
            candidatos.append(
                ruta_solicitud(job.catalog_request_id) / "files" / nombre
            )
        candidatos.append(workspace / "files" / nombre)
        for candidato in candidatos:
            if candidato.is_file():
                shutil.copy2(candidato, objetivo)
                break


def ruta_log(workspace: Path) -> Path:
    return workspace / "logs" / "pipeline.log"


def leer_log(workspace: Path, max_lineas: int = 200) -> list[str]:
    ruta = ruta_log(workspace)
    if not ruta.is_file():
        return []
    try:
        with ruta.open(encoding="utf-8", errors="replace") as archivo:
            lineas = archivo.readlines()
    except OSError:
        return []
    return [linea.rstrip("\n") for linea in lineas[-max_lineas:]]
