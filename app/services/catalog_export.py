"""Catálogo sanitizado y mapas agregados para descarga."""

from __future__ import annotations

import math
import threading
from datetime import datetime
from pathlib import Path

from . import panels, plots, ubicacion
from .analysts import campos_analista
from .colores import COLOR_NO_PERCIBIDO, COLOR_PERCIBIDO
from .results import exportar_filas, leer_csv, leer_todo

PLANTAS = (
    ("nacional", "Chile continental", "Nacional"),
    ("insular", "Territorio insular", "Insular"),
    ("antartico", "Territorio antártico", "Antártico"),
    ("otros", "Otros", None),
)

VERSION_MAPAS = "catalogo-v14"
MARGEN_CONTEXTO_PERFIL = (2.0, 1.5)
SPAN_LOCAL_PLANTA = 6.0
MARGEN_LOCAL_PLANTA = 0.5

_CACHE: dict[tuple, dict] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAXIMO = 16
_CACHE_OPCIONES: dict[tuple, tuple[list[str], list[str]]] = {}
_CACHE_OPCIONES_LOCK = threading.Lock()

CAMPOS_CATALOGO = (
    ("Fecha_Hora", "Fecha y hora"),
    ("Latitud", "Latitud"),
    ("Longitud", "Longitud"),
    ("Prof.", "Prof. (km)"),
    ("Mag.", "Mag."),
    ("Tipo_mag.", "Tipo mag."),
    ("Referencia", "Referencia geográfica"),
)

CAMPOS_FILTRO = (
    ("Fecha_Hora", "Fecha y hora", "fecha"),
    ("Latitud", "Latitud", "numero"),
    ("Longitud", "Longitud", "numero"),
    ("Prof.", "Prof. (km)", "numero"),
    ("Mag.", "Mag.", "numero"),
    ("Tipo_mag.", "Tipo mag.", "texto"),
    ("Referencia", "Referencia geográfica", "texto"),
    ("Analista", "Analista", "texto"),
    ("Analista probable", "Analista probable", "texto"),
)


def _columnas_filtro(
    columnas: list[str], excluir: set[str] | None = None
) -> list[dict]:
    """Columnas principales del catálogo que se pueden filtrar."""
    disponibles = set(columnas)
    excluidas = set(excluir or ())
    resultado = []
    for clave, titulo, tipo in CAMPOS_FILTRO:
        if clave in excluidas:
            continue
        if clave in disponibles:
            resultado.append(
                {"clave": clave, "titulo": titulo, "tipo": tipo}
            )
        elif (
            clave == "Referencia"
            and "referencia" in disponibles
            and "referencia" not in excluidas
        ):
            resultado.append(
                {"clave": "referencia", "titulo": titulo, "tipo": tipo}
            )
    return resultado


def _opciones_filtro(
    workspace: Path, archivo: str, ocultar_analista: bool
) -> tuple[list[str], list[str]]:
    """Analistas y tipos de magnitud de la fuente completa."""
    raiz = workspace.resolve()
    ruta = (
        (raiz / archivo).resolve()
        if "/" in archivo
        else (raiz / "resultados" / archivo).resolve()
    )
    if not ruta.is_file() or not ruta.is_relative_to(raiz):
        return [], []
    try:
        estado = ruta.stat()
        clave = (
            str(ruta),
            estado.st_mtime_ns,
            estado.st_size,
            ocultar_analista,
        )
    except OSError:
        clave = None
    if clave is not None:
        with _CACHE_OPCIONES_LOCK:
            guardado = _CACHE_OPCIONES.get(clave)
            if guardado is not None:
                return list(guardado[0]), list(guardado[1])
    ocultas = set(campos_analista()) if ocultar_analista else set()
    columnas, filas = leer_csv(ruta)
    disponibles = set(columnas)
    claves_analista = [
        clave
        for clave in ("Analista", "Analista probable")
        if clave in disponibles and clave not in ocultas
    ]
    analistas = set()
    tipos = set()
    for fila in filas:
        for clave_analista in claves_analista:
            valor = str(fila.get(clave_analista, "")).strip()
            if valor:
                analistas.add(valor)
        tipo = str(fila.get("Tipo_mag.", "")).strip()
        if tipo:
            tipos.add(tipo)
    resultado = (sorted(analistas), sorted(tipos))
    if clave is not None:
        with _CACHE_OPCIONES_LOCK:
            if len(_CACHE_OPCIONES) >= _CACHE_MAXIMO:
                _CACHE_OPCIONES.clear()
            _CACHE_OPCIONES[clave] = (
                list(resultado[0]),
                list(resultado[1]),
            )
    return resultado


def _texto_txt(valor) -> str:
    texto = str(valor or "").strip()
    return texto if texto else "--"


def _primer_valor(fila: dict, claves: tuple[str, ...]) -> str:
    for clave in claves:
        valor = str(fila.get(clave, "") or "").strip()
        if valor and valor not in {"--", "-", "N/A", "NA"}:
            return valor
    return ""


def _a_float(valor) -> float | None:
    texto = str(valor or "").strip().replace(",", ".")
    if not texto:
        return None
    try:
        numero = float(texto)
    except ValueError:
        return None
    return numero if math.isfinite(numero) else None


def _numero_txt(valor, decimales: int) -> str:
    numero = _a_float(valor)
    if numero is None:
        return "--"
    return f"{numero:.{decimales}f}"


def _fecha_txt(valor) -> str:
    texto = " ".join(str(valor or "").replace("T", " ").split())
    if not texto:
        return "--"
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        return "--"
    return fecha.strftime("%Y-%m-%d %H:%M:%S")


def _localidades_catalogo(workspace: Path) -> list[dict]:
    rutas = (
        workspace / "localidades.csv",
        Path(__file__).resolve().parents[2] / "core_data" / "localidades.csv",
    )
    for ruta in rutas:
        if not ruta.is_file():
            continue
        try:
            _columnas, filas = leer_csv(ruta)
        except OSError:
            continue
        localidades = []
        for fila in filas:
            try:
                localidades.append(
                    {
                        "nombre": str(fila.get("Nombre", "")).strip(),
                        "lon": float(fila.get("Lon", "")),
                        "lat": float(fila.get("Lat", "")),
                    }
                )
            except (TypeError, ValueError):
                continue
        if localidades:
            return localidades
    return []


def _referencia_localidad(lon: float, lat: float, localidades: list[dict]) -> str:
    if not localidades:
        return "--"
    mejor = None
    mejor_dist = None
    for localidad in localidades:
        lat_med = math.radians((lat + localidad["lat"]) / 2.0)
        dx = (lon - localidad["lon"]) * 111.0 * math.cos(lat_med)
        dy = (lat - localidad["lat"]) * 111.0
        distancia = math.hypot(dx, dy)
        if mejor_dist is None or distancia < mejor_dist:
            mejor = localidad
            mejor_dist = distancia
    if mejor is None or mejor_dist is None:
        return "--"
    lat_med = math.radians((lat + mejor["lat"]) / 2.0)
    dx = (lon - mejor["lon"]) * 111.0 * math.cos(lat_med)
    dy = (lat - mejor["lat"]) * 111.0
    direccion = ""
    if dx != 0.0 or dy != 0.0:
        angulo = math.degrees(math.atan2(dx, dy)) % 360.0
        puntos = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
        direccion = puntos[int((angulo + 22.5) // 45.0) % 8]
    if direccion:
        return f"{mejor_dist:.2f} km al {direccion} de {mejor['nombre']}"
    return f"{mejor_dist:.2f} km de {mejor['nombre']}"


def txt_catalogo(filas: list[dict], workspace: Path) -> str:
    """TXT tabulado sin encabezado, una línea por evento."""
    localidades = None
    lineas = []
    for fila in filas:
        lat = _a_float(fila.get("Latitud"))
        lon = _a_float(fila.get("Longitud"))
        referencia = _primer_valor(fila, ("Referencia", "referencia"))
        if not referencia:
            if localidades is None:
                localidades = _localidades_catalogo(workspace)
            if lat is not None and lon is not None:
                referencia = _referencia_localidad(lon, lat, localidades)
            else:
                referencia = "--"
        percibido = _texto_txt(
            _primer_valor(
                fila,
                ("Percep.", "Percibido", "percibido", "percep"),
            )
        )
        lineas.append(
            "\t".join(
                (
                    _fecha_txt(fila.get("Fecha_Hora")),
                    _numero_txt(fila.get("Latitud"), 3),
                    _numero_txt(fila.get("Longitud"), 3),
                    _numero_txt(fila.get("Prof."), 1),
                    _numero_txt(fila.get("Mag."), 1),
                    _texto_txt(fila.get("Tipo_mag.")),
                    percibido,
                    referencia or "--",
                )
            )
        )
    return "\n".join(lineas) + ("\n" if lineas else "")


def leeme_catalogo(
    titulo: str,
    total: int,
    filtros_texto: str,
    job_id: str,
) -> str:
    """Texto de ayuda incluido en el ZIP del catálogo."""
    return "\n".join(
        (
            f"Catálogo {titulo}",
            f"Trabajo {job_id}",
            f"Eventos: {total}",
            filtros_texto,
            "",
            "Contenido del ZIP:",
            "- catalogo.csv: tabla de eventos filtrada.",
            "- catalogo.txt: una línea por evento, sin encabezado, "
            "campos separados por tabulación.",
            "- planta_*.png, perfil_*.png, perfil_*_planta.png: mapas "
            "del catálogo, según las opciones seleccionadas.",
            "",
            "Formato de catalogo.txt:",
            "fecha y hora, latitud, longitud, profundidad, magnitud, "
            "tipo, percibido, referencia.",
            "Fecha: AAAA-MM-DD HH:MM:SS.",
            "Latitud y longitud: 3 decimales.",
            "Profundidad y magnitud: 1 decimal.",
            "",
            "Notas:",
            "- -- significa dato no disponible en la fuente.",
            "- El percibido no se estima: si la fuente no lo informa, "
            "se escribe --.",
            "- Si la referencia no viene en la fuente, se calcula con la "
            "localidad más cercana.",
        )
    ) + "\n"


def _campos_salida(columnas: list[str]) -> list[tuple[str, str]]:
    disponibles = set(columnas)
    campos = []
    for clave, titulo in CAMPOS_CATALOGO:
        if clave == "Referencia":
            if "Referencia" not in disponibles and "referencia" not in disponibles:
                continue
        if clave not in disponibles:
            continue
        campos.append((clave, titulo))
    return campos


def _valor(fila: dict, clave: str):
    if clave == "Referencia":
        return fila.get("Referencia") or fila.get("referencia", "")
    return fila.get(clave, "")


def _radio_influencia(mag) -> float:
    """Radio de influencia en km según magnitud."""
    try:
        valor = float(str(mag).strip())
    except (TypeError, ValueError):
        return 200.0
    if valor < 4.0:
        return 200.0
    if valor < 5.0:
        return 300.0
    if valor < 6.0:
        return 400.0
    return 500.0


def _categoria_planta(evento: dict) -> str:
    territorio = evento.get("territorio") or "Otros"
    if territorio != "Otros":
        return territorio
    distancia = ubicacion.distancia_chile_km(evento["lat"], evento["lon"])
    radio = _radio_influencia(evento.get("mag"))
    if distancia is None or distancia <= radio:
        return "Nacional"
    return "Otros"


def preparar_catalogo(
    workspace: Path,
    archivo: str,
    opcion: str,
    *,
    q: str = "",
    filtros: dict[str, str] | None = None,
    sort: str = "",
    direccion: str = "asc",
    ocultar_analista: bool = False,
    incluir_txt: bool = True,
) -> dict:
    """CSV sanitizado, eventos y perfiles del catálogo filtrado (con caché)."""
    clave = _clave_cache(
        workspace,
        archivo,
        opcion,
        q=q,
        filtros=filtros,
        sort=sort,
        direccion=direccion,
        ocultar_analista=ocultar_analista,
        incluir_txt=incluir_txt,
    )
    with _CACHE_LOCK:
        guardado = _CACHE.get(clave)
    if guardado is not None:
        return guardado
    datos = _preparar_catalogo(
        workspace,
        archivo,
        opcion,
        q=q,
        filtros=filtros,
        sort=sort,
        direccion=direccion,
        ocultar_analista=ocultar_analista,
        incluir_txt=incluir_txt,
    )
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAXIMO:
            _CACHE.clear()
        _CACHE[clave] = datos
    return datos


def _clave_cache(
    workspace: Path,
    archivo: str,
    opcion: str,
    *,
    q: str,
    filtros: dict[str, str] | None,
    sort: str,
    direccion: str,
    ocultar_analista: bool,
    incluir_txt: bool,
) -> tuple:
    ruta = workspace / archivo
    try:
        estado = ruta.stat()
        firma = (estado.st_mtime_ns, estado.st_size)
    except OSError:
        firma = None
    return (
        str(ruta),
        firma,
        opcion,
        q,
        tuple(sorted((filtros or {}).items())),
        sort,
        direccion,
        ocultar_analista,
        incluir_txt,
    )


def limpiar_cache() -> None:
    """Vacía la caché de catálogos preparados (útil en pruebas)."""
    with _CACHE_LOCK:
        _CACHE.clear()
    with _CACHE_OPCIONES_LOCK:
        _CACHE_OPCIONES.clear()


def _clasificaciones_panel(workspace: Path, opcion: str) -> dict[str, dict]:
    """Clasificación por fila del catálogo, desde el caché de Paneles."""
    try:
        datos = panels.cargar(workspace, f"catalogo_{opcion}")
    except Exception:  # noqa: BLE001 - se recalcula con asigna_perfiles
        return {}
    clasificaciones: dict[str, dict] = {}
    for evento in datos.get("eventos", []):
        origen = evento.get("origen") or {}
        if origen.get("tabla") != "catalogos":
            continue
        fila = origen.get("fila")
        if fila is None:
            continue
        clasificaciones[str(fila)] = {
            "perfil": evento.get("perfil"),
            "along_km": evento.get("along_km"),
            "perp_km": evento.get("perp_km"),
            "residuo_km": evento.get("residuo_km"),
            "sospechoso": bool(evento.get("sospechoso")),
        }
    return clasificaciones


def _preparar_catalogo(
    workspace: Path,
    archivo: str,
    opcion: str,
    *,
    q: str = "",
    filtros: dict[str, str] | None = None,
    sort: str = "",
    direccion: str = "asc",
    ocultar_analista: bool = False,
    incluir_txt: bool = True,
) -> dict:
    ocultas = campos_analista() if ocultar_analista else None
    filtros_limpios = {
        clave: valor
        for clave, valor in (filtros or {}).items()
        if not ocultas or clave not in ocultas
    }
    if ocultas and sort in ocultas:
        sort = ""
    columnas, filas = leer_todo(
        workspace,
        archivo,
        q=q,
        filtros=filtros_limpios,
        sort=sort,
        direccion=direccion,
        columnas_ocultas_busqueda=ocultas,
    )
    campos = _campos_salida(columnas)
    salida = [
        {titulo: _valor(fila, clave) for clave, titulo in campos}
        for fila in filas
    ]
    for item, fila in zip(salida, filas):
        try:
            item["_evento"] = f"{opcion}:{int(fila.get('_fila')):06d}"
        except (TypeError, ValueError):
            item["_evento"] = ""
        item["_fila_catalogo"] = fila.get("_fila")
    clasificaciones = _clasificaciones_panel(workspace, opcion)
    if clasificaciones:
        eventos = plots.eventos_catalogo(
            archivo,
            filas,
            opcion,
            clasificaciones=clasificaciones,
        )
    else:
        eventos = plots.eventos_catalogo(archivo, filas, opcion)
    for evento in eventos:
        evento.setdefault("lat", evento.get("latitud"))
        evento.setdefault("lon", evento.get("longitud"))
    panels.categorizar_territorio(eventos)
    for evento in eventos:
        evento["territorio"] = _categoria_planta(evento)
    perfiles = sorted(
        {
            evento.get("perfil")
            for evento in eventos
            if evento.get("perfil")
        }
    )
    perfiles_total = {
        perfil_id: sum(
            1
            for evento in eventos
            if evento.get("perfil") == perfil_id
        )
        for perfil_id in perfiles
    }
    plantas = []
    for clave, titulo, territorio in PLANTAS:
        categoria = "Otros" if territorio is None else territorio
        eventos_planta = [
            evento
            for evento in eventos
            if evento.get("territorio") == categoria
        ]
        if eventos_planta:
            plantas.append(
                {
                    "clave": clave,
                    "titulo": titulo,
                    "territorio": territorio,
                    "eventos": eventos_planta,
                    "total": len(eventos_planta),
                    "vista_local": _tiene_vista_local(eventos_planta),
                }
            )
    ids_filtrados = []
    for fila in filas:
        indice = fila.get("_fila")
        try:
            ids_filtrados.append(f"{opcion}:{int(indice):06d}")
        except (TypeError, ValueError):
            continue
    opciones_analista, opciones_tipo_mag = _opciones_filtro(
        workspace, archivo, ocultar_analista
    )
    return {
        "campos": [titulo for _clave, titulo in campos],
        "columnas_filtro": _columnas_filtro(
            columnas,
            set(campos_analista()) if ocultar_analista else None,
        ),
        "opciones_analista": opciones_analista,
        "opciones_tipo_mag": opciones_tipo_mag,
        "txt": txt_catalogo(filas, workspace) if incluir_txt else "",
        "filas": salida,
        "eventos": eventos,
        "perfiles": perfiles,
        "perfiles_total": perfiles_total,
        "plantas": plantas,
        "total": len(salida),
        "ids_filtrados": ids_filtrados,
    }


def csv_catalogo(datos: dict) -> bytes:
    return exportar_filas(datos["campos"], datos["filas"])


def resumen_mapa(
    titulo: str,
    total: int,
    filtros: str,
    job_id: str,
    mapa: str = "",
) -> dict:
    subtitulo = [f"Fuente: {titulo}", f"Eventos: {total}"]
    if mapa:
        subtitulo.insert(0, f"Mapa: {mapa}")
    if filtros:
        subtitulo.append(filtros)
    return {
        "titulo": f"Catálogo {titulo}",
        "subtitulo": subtitulo,
        "filas": [],
        "nota": None,
        "pie": f"RCS Web · trabajo {job_id}",
    }


def _orden_para_mapa(eventos: list[dict]) -> list[dict]:
    """Deja los percibidos al final para que se dibujen sobre los demás."""
    return sorted(
        eventos,
        key=lambda evento: (
            1
            if str(evento.get("percibido", "")).strip().upper() == "S"
            else 0
        ),
    )


def _leyenda_items(eventos: list[dict]) -> list[dict]:
    """Leyenda mínima: solo las categorías presentes en el mapa."""
    percibidos = sum(
        1
        for evento in eventos
        if str(evento.get("percibido", "")).strip().upper() == "S"
    )
    total = len(eventos)
    con_dato = any(str(evento.get("percibido", "")).strip() for evento in eventos)
    items = []
    if total > percibidos:
        items.append(
            {
                "etiqueta": (
                    "Sismo no percibido" if con_dato else "Sismo registrado"
                ),
                "color": COLOR_NO_PERCIBIDO,
            }
        )
    if percibidos:
        items.append(
            {"etiqueta": "Sismo percibido", "color": COLOR_PERCIBIDO}
        )
    return items


def _contexto_otros(eventos: list[dict]) -> tuple[float, float] | None:
    """Punto de Chile más cercano al centro de los eventos de Otros."""
    if not eventos:
        return None
    lat = sum(float(evento["lat"]) for evento in eventos) / len(eventos)
    lon = sum(float(evento["lon"]) for evento in eventos) / len(eventos)
    return ubicacion.punto_cercano_chile(lat, lon)


def _centro_eventos(eventos: list[dict]) -> tuple[float, float] | None:
    """Centro ``(lon, lat)`` de los eventos con coordenadas válidas."""
    lons = []
    lats = []
    for evento in eventos:
        try:
            lons.append(float(evento["longitud"]))
            lats.append(float(evento["latitud"]))
        except (TypeError, ValueError, KeyError):
            continue
    if not lons:
        return None
    return (sum(lons) / len(lons), sum(lats) / len(lats))


def _bbox_eventos(
    eventos: list[dict],
) -> tuple[float, float, float, float] | None:
    """Caja ``(lon_min, lon_max, lat_min, lat_max)`` de los eventos."""
    lons = []
    lats = []
    for evento in eventos:
        try:
            lons.append(float(evento["longitud"]))
            lats.append(float(evento["latitud"]))
        except (TypeError, ValueError, KeyError):
            continue
    if not lons:
        return None
    return (min(lons), max(lons), min(lats), max(lats))


def _tiene_vista_local(eventos: list[dict]) -> bool:
    """True si los eventos están lo bastante agrupados para una vista local."""
    bbox = _bbox_eventos(eventos)
    if bbox is None:
        return False
    lon_min, lon_max, lat_min, lat_max = bbox
    return max(lon_max - lon_min, lat_max - lat_min) <= SPAN_LOCAL_PLANTA


def _extent_local(
    eventos: list[dict],
) -> tuple[float, float, float, float] | None:
    """Extensión ajustada a la caja de los eventos con margen local."""
    bbox = _bbox_eventos(eventos)
    if bbox is None:
        return None
    lon_min, lon_max, lat_min, lat_max = bbox
    return (
        max(-180.0, lon_min - MARGEN_LOCAL_PLANTA),
        min(180.0, lon_max + MARGEN_LOCAL_PLANTA),
        max(-90.0, lat_min - MARGEN_LOCAL_PLANTA),
        min(90.0, lat_max + MARGEN_LOCAL_PLANTA),
    )


def mapa_planta(
    workspace: Path,
    planta: dict,
    opcion: str,
    *,
    cache_key: str,
    resumen: dict,
    sin_leyenda: bool = False,
    zoom: float = 1.0,
    vista: str = "regional",
) -> bytes | None:
    if not planta["eventos"]:
        return None
    if vista == "local" and not planta.get("vista_local"):
        vista = "regional"
    extent = (
        _extent_local(planta["eventos"]) if vista == "local" else None
    )
    contexto = (
        _contexto_otros(planta["eventos"])
        if vista == "regional" and planta["clave"] == "otros"
        else None
    )
    sufijo_contexto = (
        f"|ctx:{contexto[0]:.3f},{contexto[1]:.3f}" if contexto else ""
    )
    sufijo_leyenda = "|sinleyenda" if sin_leyenda else ""
    return plots.generar_mapa_grupo(
        workspace,
        _orden_para_mapa(planta["eventos"]),
        opcion,
        None if sin_leyenda else resumen,
        VERSION_MAPAS
        + "|"
        + cache_key
        + "|planta|"
        + planta["clave"]
        + sufijo_contexto
        + sufijo_leyenda
        + f"|vista:{vista}"
        + f"|zoom:{zoom:.2f}",
        modo="planta",
        territorio=planta["territorio"],
        leyenda=False,
        sospechosos=False,
        leyenda_items=(
            None if sin_leyenda else _leyenda_items(planta["eventos"])
        ),
        contexto=contexto,
        extent=extent,
        zoom=zoom,
    )


def mapa_perfil(
    workspace: Path,
    datos: dict,
    opcion: str,
    perfil_id: str,
    *,
    cache_key: str,
    resumen: dict,
    modo: str = "auto",
    sin_leyenda: bool = False,
    zoom: float = 1.0,
) -> bytes | None:
    eventos = [
        evento
        for evento in datos["eventos"]
        if evento.get("perfil") == perfil_id
    ]
    if not eventos:
        return None
    centro = _centro_eventos(eventos) if modo == "auto" else None
    # extender_extent() espera (lat, lon); _centro_eventos() devuelve (lon, lat).
    contexto = (centro[1], centro[0]) if centro is not None else None
    contexto_margen = (
        MARGEN_CONTEXTO_PERFIL if contexto is not None else None
    )
    sufijo_leyenda = "|sinleyenda" if sin_leyenda else ""
    sufijo_contexto = "|ctxperfil" if contexto is not None else ""
    return plots.generar_mapa_grupo(
        workspace,
        _orden_para_mapa(eventos),
        opcion,
        None if sin_leyenda else resumen,
        VERSION_MAPAS
        + "|"
        + cache_key
        + "|perfil|"
        + perfil_id
        + "|"
        + modo
        + sufijo_leyenda
        + sufijo_contexto
        + f"|zoom:{zoom:.2f}",
        modo=modo,
        leyenda=False,
        sospechosos=False,
        leyenda_items=None if sin_leyenda else _leyenda_items(eventos),
        contexto=contexto,
        contexto_margen=contexto_margen,
        zoom=zoom,
    )


__all__ = [
    "CAMPOS_CATALOGO",
    "PLANTAS",
    "VERSION_MAPAS",
    "csv_catalogo",
    "leeme_catalogo",
    "mapa_perfil",
    "mapa_planta",
    "preparar_catalogo",
    "resumen_mapa",
    "txt_catalogo",
]
