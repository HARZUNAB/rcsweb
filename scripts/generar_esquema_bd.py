"""Genera los diagramas de esquema de base de datos para el manual técnico."""

from __future__ import annotations

from pathlib import Path

import matplotlib
from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
IMG = RAIZ / "docs" / "img"
FUENTES = Path(matplotlib.get_data_path()) / "fonts" / "ttf"

AZUL = "#1f3a5f"
TEXTO = "#1f2933"
GRIS = "#52606d"
BORDE = "#dbe4ee"
RELLENO_ACTIVO = "#eef4fa"
RELLENO_RESERVADO = "#f7f7f4"
RELLENO_ARCHIVO = "#e8f0fb"
RELLENO_TITULO = "#ffffff"


def _fuente(tamano: int, negrita: bool = False):
    nombre = "DejaVuSans-Bold.ttf" if negrita else "DejaVuSans.ttf"
    return ImageFont.truetype(str(FUENTES / nombre), tamano)


def _texto(dibujo, x, y, texto, tamano=15, negrita=False, color=TEXTO, ancho=None):
    fuente = _fuente(tamano, negrita)
    if ancho is None:
        dibujo.text((x, y), texto, font=fuente, fill=color)
        return
    palabras = str(texto).split()
    linea = ""
    for palabra in palabras:
        candidata = (linea + " " + palabra).strip()
        if dibujo.textlength(candidata, font=fuente) <= ancho:
            linea = candidata
        else:
            dibujo.text((x, y), linea, font=fuente, fill=color)
            y += tamano + 5
            linea = palabra
    if linea:
        dibujo.text((x, y), linea, font=fuente, fill=color)


def _linea_discontinua(dibujo, inicio, fin, color=GRIS, ancho=2, paso=10):
    x1, y1 = inicio
    x2, y2 = fin
    largo = max(abs(x2 - x1), abs(y2 - y1))
    if largo == 0:
        return
    dx = (x2 - x1) / largo
    dy = (y2 - y1) / largo
    recorrido = 0
    while recorrido < largo:
        fin_tramo = min(recorrido + paso, largo)
        dibujo.line(
            (
                x1 + dx * recorrido,
                y1 + dy * recorrido,
                x1 + dx * fin_tramo,
                y1 + dy * fin_tramo,
            ),
            fill=color,
            width=ancho,
        )
        recorrido += paso * 2


def _flecha(dibujo, puntos, color=GRIS, ancho=2, discontinua=False, etiqueta=None):
    for indice in range(len(puntos) - 1):
        inicio = puntos[indice]
        fin = puntos[indice + 1]
        if discontinua:
            _linea_discontinua(dibujo, inicio, fin, color=color, ancho=ancho)
        else:
            dibujo.line((*inicio, *fin), fill=color, width=ancho)
    (x1, y1), (x2, y2) = puntos[-2], puntos[-1]
    largo = max(abs(x2 - x1), abs(y2 - y1)) or 1
    dx = (x2 - x1) / largo
    dy = (y2 - y1) / largo
    punta = 10
    base_x = x2 - dx * punta
    base_y = y2 - dy * punta
    normal_x = -dy * 5
    normal_y = dx * 5
    dibujo.polygon(
        [
            (x2, y2),
            (base_x + normal_x, base_y + normal_y),
            (base_x - normal_x, base_y - normal_y),
        ],
        fill=color,
    )
    if etiqueta:
        medio_x = (puntos[0][0] + puntos[-1][0]) / 2
        medio_y = (puntos[0][1] + puntos[-1][1]) / 2
        _texto(dibujo, medio_x + 6, medio_y - 18, etiqueta, 13, color=GRIS)


def _caja(
    dibujo,
    x,
    y,
    ancho,
    alto,
    titulo,
    campos,
    *,
    relleno=RELLENO_ACTIVO,
    borde=AZUL,
    discontinua=False,
    tamano_titulo=22,
    tamano_campo=17,
):
    if discontinua:
        _linea_discontinua(
            dibujo,
            (x, y),
            (x + ancho, y),
            color=borde,
            ancho=2,
        )
        _linea_discontinua(
            dibujo,
            (x + ancho, y),
            (x + ancho, y + alto),
            color=borde,
            ancho=2,
        )
        _linea_discontinua(
            dibujo,
            (x + ancho, y + alto),
            (x, y + alto),
            color=borde,
            ancho=2,
        )
        _linea_discontinua(
            dibujo,
            (x, y + alto),
            (x, y),
            color=borde,
            ancho=2,
        )
    else:
        dibujo.rounded_rectangle(
            (x, y, x + ancho, y + alto),
            radius=12,
            fill=relleno,
            outline=borde,
            width=2,
        )
    dibujo.line(
        (x + 2, y + 38, x + ancho - 2, y + 38),
        fill=borde,
        width=1,
    )
    _texto(dibujo, x + 14, y + 8, titulo, tamano_titulo, True, AZUL)
    cursor = y + 46
    for campo in campos:
        _texto(dibujo, x + 14, cursor, campo, tamano_campo, color=TEXTO)
        cursor += tamano_campo + 6


def _leyenda(dibujo, x, y):
    dibujo.rounded_rectangle(
        (x, y, x + 190, y + 46), radius=8, fill=RELLENO_ACTIVO, outline=AZUL, width=2
    )
    _texto(dibujo, x + 12, y + 12, "Tabla activa", 14, color=TEXTO)
    _linea_discontinua(
        dibujo,
        (x + 215, y + 12),
        (x + 285, y + 12),
        color="#7b8794",
        ancho=2,
    )
    _texto(dibujo, x + 295, y + 3, "Tabla reservada", 14, color=GRIS)
    _flecha(dibujo, [(x + 215, y + 36), (x + 285, y + 36)], color=GRIS, ancho=2)
    _texto(dibujo, x + 295, y + 27, "Clave foránea", 14, color=GRIS)


def _base_datos():
    ancho, alto = 1600, 1100
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)

    _texto(dibujo, 50, 30, "Esquema relacional de RCS Web", 32, True, AZUL)
    _texto(
        dibujo,
        50,
        72,
        "PostgreSQL 16 · tablas activas, claves foráneas y control de migraciones",
        17,
        color=GRIS,
    )
    _leyenda(dibujo, 1160, 28)

    _caja(
        dibujo,
        220,
        130,
        320,
        155,
        "audit_log",
        [
            "PK id",
            "FK user_id → users",
            "action / entity",
            "created_at",
        ],
    )
    _caja(
        dibujo,
        620,
        130,
        330,
        175,
        "users",
        [
            "PK id",
            "username (único)",
            "role / active",
        ],
    )
    _caja(
        dibujo,
        80,
        380,
        350,
        205,
        "catalog_requests",
        [
            "PK id (UUID)",
            "mode / status",
            "FK requested_by_id → users",
        ],
    )
    _caja(
        dibujo,
        1150,
        380,
        350,
        235,
        "jobs",
        [
            "PK id (UUID)",
            "status / progress",
            "FK created_by_id → users",
            "FK catalog_request_id",
        ],
    )
    _caja(
        dibujo,
        80,
        660,
        350,
        185,
        "catalog_request_files",
        [
            "PK id",
            "FK request_id → catalog_requests",
            "kind / status",
        ],
    )
    _caja(
        dibujo,
        560,
        670,
        320,
        150,
        "job_files",
        [
            "PK id",
            "FK job_id → jobs",
            "kind / sha256",
        ],
    )
    _caja(
        dibujo,
        940,
        670,
        320,
        170,
        "job_sources",
        [
            "PK id",
            "FK job_id → jobs",
            "kind / format",
            "FK catalog_file_id",
        ],
    )
    _caja(
        dibujo,
        1300,
        670,
        250,
        150,
        "job_steps",
        [
            "PK id",
            "FK job_id → jobs",
            "script / status",
        ],
    )
    _caja(
        dibujo,
        940,
        890,
        320,
        140,
        "job_artifacts",
        [
            "PK id",
            "FK job_id → jobs",
            "tipo / ruta",
        ],
    )
    _caja(
        dibujo,
        1300,
        890,
        250,
        90,
        "alembic_version",
        ["PK version_num"],
        relleno="#f7f7f4",
        borde="#7b8794",
    )
    _caja(
        dibujo,
        80,
        880,
        350,
        125,
        "event_review_requests",
        [
            "PK id",
            "FK job_id → jobs",
            "source_id / event_id",
            "FK requested_by_id → users",
        ],
        relleno=RELLENO_ACTIVO,
        borde=AZUL,
    )

    _flecha(dibujo, [(620, 210), (545, 210)], etiqueta="1:N")
    _flecha(dibujo, [(730, 305), (255, 380)], etiqueta="1:N")
    _flecha(dibujo, [(900, 305), (1325, 380)], etiqueta="1:N")
    _flecha(dibujo, [(430, 470), (1150, 470)], etiqueta="1:N")
    _flecha(dibujo, [(255, 585), (255, 660)], etiqueta="1:N")
    _flecha(
        dibujo,
        [(430, 760), (480, 760), (480, 855), (1100, 855), (1100, 840)],
    )
    _flecha(dibujo, [(1230, 615), (760, 670)], etiqueta="1:N")
    _flecha(dibujo, [(1300, 615), (1080, 670)], etiqueta="1:N")
    _flecha(dibujo, [(1425, 615), (1425, 670)], etiqueta="1:N")
    _flecha(
        dibujo,
        [(1500, 500), (1570, 500), (1570, 1010), (1260, 1010)],
        etiqueta="1:N",
    )

    _texto(
        dibujo,
        50,
        1055,
        "Los resultados sísmicos y mapas no se guardan en estas tablas: viven en el workspace.",
        14,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_bd.png", optimize=True)
    return imagen.size


def _catalogos():
    ancho, alto = 1600, 1080
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)

    _texto(dibujo, 50, 30, "Catálogos de fuentes y catálogo canónico", 32, True, AZUL)
    _texto(
        dibujo,
        50,
        72,
        "Los catálogos no se cargan en PostgreSQL: se normalizan como archivos y JSONL.",
        17,
        color=GRIS,
    )
    _leyenda(dibujo, 1160, 28)

    dibujo.rounded_rectangle(
        (30, 110, 830, 760),
        radius=14,
        outline="#7b8794",
        width=2,
    )
    _texto(dibujo, 50, 118, "workspace/<job_id>/", 18, True, GRIS)

    dibujo.rounded_rectangle(
        (880, 110, 1570, 1020),
        radius=14,
        outline="#7b8794",
        width=2,
    )
    _texto(dibujo, 900, 118, "PostgreSQL · esquema canónico reservado", 18, True, GRIS)

    _caja(
        dibujo,
        60,
        165,
        350,
        120,
        "Eventquery (CSV)",
        [
            "datos/new_2_<eventquery>.csv",
            "time · lat · lon · depth",
            "mag · tipo_mag · ref · perc",
        ],
        relleno=RELLENO_ARCHIVO,
    )
    _caja(
        dibujo,
        60,
        310,
        350,
        120,
        "SeisComp (CSV)",
        [
            "seiscomp_<inicio>_<fin>.csv",
            "datos/seiscomp_parametros.csv",
            "ot_utc · lat · lon · prof",
        ],
        relleno=RELLENO_ARCHIVO,
    )
    _caja(
        dibujo,
        60,
        455,
        350,
        120,
        "Seisan (select.out)",
        [
            "select.out (texto)",
            "datos/salida_collect.csv",
            "eventos · orígenes · magnitudes",
        ],
        relleno=RELLENO_ARCHIVO,
    )
    _caja(
        dibujo,
        480,
        260,
        300,
        150,
        "Pipeline / adaptadores",
        [
            "normaliza cada fuente",
            "compara y cruza resultados",
            "escribe el catálogo canónico",
        ],
    )
    _caja(
        dibujo,
        480,
        500,
        300,
        220,
        "Catálogo canónico JSONL",
        [
            "catalogo/<source_id>/eventos.jsonl",
            "source_id · event_id · event_time",
            "latitude · longitude · depth_km",
            "magnitude · agency · analyst",
            "status · is_preferred · is_published",
        ],
    )
    _caja(
        dibujo,
        930,
        160,
        330,
        180,
        "catalog_events",
        [
            "PK id · FK job_id → jobs",
            "source_id / event_id",
            "event_time · magnitude",
            "status · is_preferred",
        ],
        relleno=RELLENO_RESERVADO,
        borde="#7b8794",
        discontinua=True,
    )
    _caja(
        dibujo,
        930,
        370,
        330,
        180,
        "stations",
        [
            "PK id · FK job_id → jobs",
            "source_id",
            "network · station · channel",
            "status",
        ],
        relleno=RELLENO_RESERVADO,
        borde="#7b8794",
        discontinua=True,
    )
    _caja(
        dibujo,
        930,
        580,
        330,
        180,
        "arrivals",
        [
            "PK id · FK job_id → jobs",
            "source_id / event_id",
            "phase · pick_time",
            "pick_status · weight",
        ],
        relleno=RELLENO_RESERVADO,
        borde="#7b8794",
        discontinua=True,
    )
    _caja(
        dibujo,
        930,
        790,
        330,
        180,
        "waveform_availability",
        [
            "PK id · FK job_id → jobs",
            "source_id / event_id",
            "window_start / end · status",
        ],
        relleno=RELLENO_RESERVADO,
        borde="#7b8794",
        discontinua=True,
    )
    _caja(
        dibujo,
        60,
        800,
        350,
        130,
        "catalog_request_files",
        [
            "PK id · FK request_id",
            "kind · format · status",
            "stored_path · sha256",
        ],
    )
    _caja(
        dibujo,
        480,
        800,
        300,
        130,
        "job_sources",
        [
            "PK id · FK job_id → jobs",
            "kind · format · role",
            "capabilities (tabla hija)",
        ],
    )

    _flecha(dibujo, [(410, 225), (480, 320)])
    _flecha(dibujo, [(410, 370), (480, 370)])
    _flecha(dibujo, [(410, 515), (480, 430)])
    _flecha(dibujo, [(630, 410), (630, 500)], etiqueta="escribe")
    _flecha(
        dibujo,
        [(780, 540), (860, 540), (860, 250), (930, 250)],
        discontinua=True,
    )
    _flecha(
        dibujo,
        [(780, 560), (890, 560), (890, 460), (930, 460)],
        discontinua=True,
    )
    _flecha(
        dibujo,
        [(780, 580), (900, 580), (900, 670), (930, 670)],
        discontinua=True,
    )
    _flecha(
        dibujo,
        [(780, 600), (910, 600), (910, 880), (930, 880)],
        discontinua=True,
    )
    _flecha(dibujo, [(410, 865), (480, 865)])
    _flecha(dibujo, [(630, 800), (630, 720)], discontinua=True, etiqueta="enlace lógico")

    _texto(
        dibujo,
        50,
        1045,
        "Las tablas de la derecha existen por migración, pero el pipeline actual no las llena.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_catalogos.png", optimize=True)
    return imagen.size



# --- Diagramas detallados de la arquitectura de datos -----------------------

DIAGRAMAS_DETALLE = {
    "esquema_bd_trabajos.png": {
        "users",
        "user_roles",
        "user_analyst_aliases",
        "catalog_requests",
        "catalog_request_files",
        "catalog_request_sources",
        "jobs",
        "job_files",
        "job_sources",
        "job_source_capabilities",
        "job_steps",
        "job_artifacts",
        "audit_log",
        "user_history",
        "alembic_version",
    },
    "esquema_bd_revisiones.png": {
        "users",
        "event_review_requests",
        "review_requests",
        "review_request_events",
        "review_request_event_waveforms",
        "review_request_cc_recipients",
        "review_request_notifications",
        "review_request_notification_recipients",
        "review_request_history",
        "event_cases",
        "event_case_episodes",
        "event_case_observations",
    },
    "esquema_bd_senal_catalogos.png": {
        "users",
        "jobs",
        "catalog_events",
        "stations",
        "arrivals",
        "waveform_availability",
        "picks_signal_results",
        "picks_signal_runs",
        "picks_signal_run_items",
    },
}


def _caja_auto(
    dibujo,
    x,
    y,
    ancho,
    titulo,
    campos,
    *,
    relleno=RELLENO_ACTIVO,
    borde=AZUL,
    discontinua=False,
    tamano_titulo=19,
    tamano_campo=15,
):
    alto = 46 + len(campos) * (tamano_campo + 6) + 6
    _caja(
        dibujo,
        x,
        y,
        ancho,
        alto,
        titulo,
        campos,
        relleno=relleno,
        borde=borde,
        discontinua=discontinua,
        tamano_titulo=tamano_titulo,
        tamano_campo=tamano_campo,
    )
    return alto


def _dominio(dibujo, x, y, ancho, alto, titulo, tablas, color=AZUL, relleno="#f7fafc"):
    dibujo.rounded_rectangle(
        (x, y, x + ancho, y + alto),
        radius=14,
        fill=relleno,
        outline=color,
        width=2,
    )
    _texto(dibujo, x + 16, y + 10, titulo, 20, True, color)
    cursor = y + 44
    for tabla in tablas:
        _texto(dibujo, x + 18, cursor, tabla, 14, color=TEXTO)
        cursor += 21


def _base_datos_general():
    ancho, alto = 1800, 1220
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    _texto(dibujo, 50, 28, "Arquitectura de datos de RCS Web", 34, True, AZUL)
    _texto(
        dibujo,
        50,
        72,
        "PostgreSQL 16 · dominios, tablas activas y enlaces principales",
        18,
        color=GRIS,
    )
    _leyenda(dibujo, 1250, 28)

    _dominio(
        dibujo,
        50,
        130,
        480,
        180,
        "Seguridad y trazabilidad",
        [
            "users",
            "user_roles · user_analyst_aliases",
            "audit_log · user_history",
        ],
    )
    _dominio(
        dibujo,
        50,
        350,
        480,
        150,
        "Solicitudes de catálogo",
        [
            "catalog_requests",
            "catalog_request_files",
            "catalog_request_sources",
        ],
    )
    _dominio(
        dibujo,
        50,
        540,
        480,
        420,
        "Trabajos y pipeline",
        [
            "jobs",
            "job_files · job_sources",
            "job_source_capabilities",
            "job_steps · job_artifacts",
            "alembic_version",
        ],
    )
    _dominio(
        dibujo,
        650,
        130,
        560,
        470,
        "Solicitudes de revisión",
        [
            "event_review_requests",
            "review_requests",
            "review_request_events",
            "review_request_event_waveforms",
            "review_request_cc_recipients",
            "review_request_notifications",
            "review_request_notification_recipients",
            "review_request_history",
        ],
    )
    _dominio(
        dibujo,
        650,
        650,
        560,
        310,
        "Seguimiento de calidad",
        [
            "event_cases",
            "event_case_episodes",
            "event_case_observations",
        ],
    )
    _dominio(
        dibujo,
        1340,
        130,
        410,
        360,
        "Catálogo canónico y señal",
        [
            "catalog_events",
            "stations",
            "arrivals",
            "waveform_availability",
            "picks_signal_results",
            "picks_signal_runs",
            "picks_signal_run_items",
        ],
    )
    _dominio(
        dibujo,
        1340,
        540,
        410,
        420,
        "Archivos y colas",
        [
            "workspace/<job_id>/datos",
            "catalogo/<source_id>/*.jsonl",
            "resultados/ · paneles/ · plots/",
            "revisiones/ · evidencia/ · correo/",
            "Redis: cola Celery y bandeja",
        ],
        color="#7b8794",
        relleno="#f4f6f8",
    )

    _flecha(dibujo, [(290, 310), (290, 350)], etiqueta="1:N")
    _flecha(dibujo, [(290, 500), (290, 540)], etiqueta="1:N")
    _flecha(dibujo, [(530, 700), (590, 700), (590, 360), (650, 360)], etiqueta="1:N")
    _flecha(dibujo, [(1210, 430), (1270, 430), (1270, 690), (930, 690)], etiqueta="lógico")
    _flecha(dibujo, [(530, 760), (570, 760), (570, 980), (800, 980), (800, 960)], etiqueta="1:N")
    _flecha(dibujo, [(1210, 250), (1340, 250)], etiqueta="metadatos")
    _flecha(dibujo, [(1545, 490), (1545, 540)], etiqueta="archivos")
    _flecha(dibujo, [(1340, 760), (1260, 760), (1260, 580), (1210, 580)], discontinua=True)

    _texto(
        dibujo,
        50,
        1010,
        "Los catálogos, resultados, mapas y evidencia viven en el workspace; PostgreSQL guarda metadatos, estados y trazabilidad.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1040,
        "La continuidad entre tablas y archivos usa source_id + source_event_id cuando no existe clave foránea física.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1090,
        "Los diagramas detallados por dominio muestran columnas, PK/FK y cardinalidades.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_bd.png", optimize=True)
    return imagen.size


def _base_datos_trabajos():
    ancho, alto = 1800, 1500
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    _texto(dibujo, 50, 28, "Esquema detallado · trabajos, fuentes y seguridad", 30, True, AZUL)
    _texto(dibujo, 50, 68, "Claves foráneas y cardinalidades del dominio de trabajos", 16, color=GRIS)
    _leyenda(dibujo, 1230, 24)

    _caja_auto(dibujo, 50, 130, 430, "users", [
        "PK id", "username (único)", "role / active", "email / analyst_code",
    ])
    _caja_auto(dibujo, 50, 310, 430, "user_roles", [
        "PK, FK user_id → users", "PK role",
    ])
    _caja_auto(dibujo, 50, 430, 430, "user_analyst_aliases", [
        "PK id", "FK user_id → users", "alias / orden",
    ])
    _caja_auto(dibujo, 50, 590, 430, "audit_log", [
        "PK id", "FK user_id → users", "action / entity", "created_at",
    ])
    _caja_auto(dibujo, 50, 790, 430, "user_history", [
        "PK id", "FK user_id → users", "FK actor_id → users", "action / meta",
    ])
    _caja_auto(dibujo, 50, 1010, 430, "catalog_requests", [
        "PK id (UUID)", "FK requested_by_id → users", "mode / status", "period_start / end",
    ])

    _caja_auto(dibujo, 640, 130, 450, "catalog_request_files", [
        "PK id", "FK request_id → catalog_requests", "kind / format / status", "stored_path / sha256",
    ])
    _caja_auto(dibujo, 640, 360, 450, "catalog_request_sources", [
        "PK id", "FK request_id → catalog_requests", "source_id / alias", "formato / orden",
    ])
    _caja_auto(dibujo, 640, 590, 450, "jobs", [
        "PK id (UUID)", "FK created_by_id → users", "FK catalog_request_id → catalog_requests",
        "status / progress", "period_start / end",
    ])
    _caja_auto(dibujo, 640, 900, 450, "job_files", [
        "PK id", "FK job_id → jobs", "kind / size / sha256",
    ])
    _caja_auto(dibujo, 640, 1090, 450, "job_sources", [
        "PK id", "FK job_id → jobs", "FK catalog_file_id → catalog_request_files",
        "kind / format / role",
    ])

    _caja_auto(dibujo, 1210, 130, 480, "job_source_capabilities", [
        "PK id", "FK job_source_id → job_sources", "capability / orden",
    ])
    _caja_auto(dibujo, 1210, 320, 480, "job_steps", [
        "PK id", "FK job_id → jobs", "orden / script", "status / exit_code",
    ])
    _caja_auto(dibujo, 1210, 560, 480, "job_artifacts", [
        "PK id", "FK job_id → jobs", "tipo / ruta / mime / size",
    ])
    _caja_auto(dibujo, 1210, 770, 480, "alembic_version", [
        "PK version_num",
    ], relleno="#f7f7f4", borde="#7b8794", discontinua=True)
    _caja_auto(dibujo, 1210, 910, 480, "jobs → tablas hijas", [
        "job_files · job_sources",
        "job_steps · job_artifacts",
        "picks_signal_runs (ver diagrama de señal)",
    ], relleno="#f7fafc", borde="#7b8794", discontinua=True)

    _flecha(dibujo, [(480, 210), (560, 210), (560, 1090), (640, 1090)], etiqueta="1:N")
    _flecha(dibujo, [(480, 270), (540, 270), (540, 1150), (600, 1150), (600, 1230)], etiqueta="1:N")
    _flecha(dibujo, [(480, 390), (620, 390), (620, 380), (640, 380)], etiqueta="1:N")
    _flecha(dibujo, [(480, 470), (600, 470), (600, 1190), (620, 1190), (620, 1190), (640, 1190)], etiqueta="1:N")
    _flecha(dibujo, [(480, 660), (580, 660), (580, 620), (640, 620)], etiqueta="1:N")
    _flecha(dibujo, [(480, 850), (570, 850), (570, 670), (640, 670)], etiqueta="1:N")
    _flecha(dibujo, [(480, 1080), (600, 1080), (600, 720), (640, 720)], etiqueta="1:N")
    _flecha(dibujo, [(870, 300), (870, 360)], etiqueta="1:N")
    _flecha(dibujo, [(870, 560), (870, 590)], etiqueta="1:N")
    _flecha(dibujo, [(870, 860), (870, 900)], etiqueta="1:N")
    _flecha(dibujo, [(870, 1060), (870, 1090)], etiqueta="1:N")
    _flecha(dibujo, [(1090, 790), (1150, 790), (1150, 1120), (1090, 1120)], etiqueta="1:N")
    _flecha(dibujo, [(1090, 1110), (1130, 1110), (1130, 250), (1210, 250)], etiqueta="1:N")
    _flecha(dibujo, [(1090, 650), (1130, 650), (1130, 350), (1210, 350)], etiqueta="1:N")
    _flecha(dibujo, [(1090, 680), (1160, 680), (1160, 600), (1210, 600)], etiqueta="1:N")

    _texto(
        dibujo,
        50,
        1410,
        "SET NULL: usuarios y solicitudes de catálogo opcionales. CASCADE: tablas hijas de trabajos, fuentes y archivos.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1440,
        "Los archivos del trabajo viven en workspace/<job_id>/; las tablas solo guardan metadatos y relaciones.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_bd_trabajos.png", optimize=True)
    return imagen.size


def _base_datos_revisiones():
    ancho, alto = 1800, 1480
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    _texto(dibujo, 50, 28, "Esquema detallado · revisión, notificaciones y calidad", 30, True, AZUL)
    _texto(dibujo, 50, 68, "Flujo de solicitudes, destinatarios, historial y seguimiento posterior", 16, color=GRIS)
    _leyenda(dibujo, 1230, 24)

    _caja_auto(dibujo, 50, 130, 430, "users", [
        "PK id", "username", "role / active", "email",
    ])
    _caja_auto(dibujo, 50, 330, 430, "event_review_requests", [
        "PK id", "FK job_id → jobs", "source_id / event_id", "FK requested_by_id → users", "status",
    ])
    _caja_auto(dibujo, 50, 590, 430, "review_requests", [
        "PK id", "FK job_id → jobs", "source_id", "FK created_by_id → users",
        "FK assigned_to_id → users", "status / kind", "report_path / format",
        "notified_at / closed_at",
    ])
    _caja_auto(dibujo, 50, 930, 430, "review_request_history", [
        "PK id", "request_id (sin FK)", "job_id / source_id", "action / status",
        "FK actor_id → users",
    ])

    _caja_auto(dibujo, 640, 130, 470, "review_request_events", [
        "PK id", "FK request_id → review_requests", "source_id / event_id", "source_event_id / fila_catalogo",
        "event_time / lat / lon / mag", "fila (JSON snapshot)",
    ])
    _caja_auto(dibujo, 640, 430, 470, "review_request_event_waveforms", [
        "PK, FK event_id → review_request_events", "disponibles / consultadas", "sin_datos / consultado_en",
    ])
    _caja_auto(dibujo, 640, 640, 470, "review_request_cc_recipients", [
        "PK id", "FK request_id → review_requests", "email / orden",
    ])
    _caja_auto(dibujo, 640, 820, 470, "review_request_notifications", [
        "PK id", "FK request_id → review_requests", "FK sender_id → users", "channel / status",
        "attach_report / message_id", "sent_at / error",
    ])
    _caja_auto(dibujo, 640, 1130, 470, "review_request_notification_recipients", [
        "PK id", "FK notification_id → review_request_notifications", "FK user_id → users", "email / kind",
    ])

    _caja_auto(dibujo, 1240, 130, 470, "event_cases", [
        "PK id", "source_id / local_source_event_id", "fingerprint", "event_time / lat / lon", "snapshot",
    ])
    _caja_auto(dibujo, 1240, 430, 470, "event_case_episodes", [
        "PK id", "FK case_id → event_cases", "request_id / request_event_id", "FK created_by_id → users",
        "FK assigned_to_id → users", "job_id / source_id", "verification_status",
    ])
    _caja_auto(dibujo, 1240, 760, 470, "event_case_observations", [
        "PK id", "FK case_id → event_cases", "FK episode_id → event_case_episodes", "job_id",
        "observed_status / verification_status", "changes / evidence",
    ])

    _flecha(dibujo, [(480, 210), (560, 210), (560, 360), (640, 360)], etiqueta="1:N")
    _flecha(dibujo, [(480, 250), (600, 250), (600, 680), (640, 680)], etiqueta="1:N")
    _flecha(dibujo, [(480, 230), (580, 230), (580, 850), (640, 850)], etiqueta="1:N")
    _flecha(dibujo, [(480, 520), (520, 520), (520, 620), (640, 620)], etiqueta="1:N")
    _flecha(dibujo, [(480, 780), (530, 780), (530, 1000), (640, 1000)], etiqueta="1:N")
    _flecha(dibujo, [(1110, 470), (1170, 470), (1170, 250), (1240, 250)], etiqueta="1:N")
    _flecha(dibujo, [(1110, 650), (1210, 650), (1210, 500), (1240, 500)], etiqueta="1:N")
    _flecha(dibujo, [(1110, 870), (1200, 870), (1200, 1240), (1110, 1240)], etiqueta="1:N")
    _flecha(dibujo, [(1110, 900), (1150, 900), (1150, 600), (1240, 600)], etiqueta="1:N")
    _flecha(dibujo, [(1710, 500), (1750, 500), (1750, 820), (1710, 820)], etiqueta="1:N")
    _flecha(dibujo, [(480, 970), (560, 970), (560, 540), (640, 540)], discontinua=True, etiqueta="historial")
    _flecha(dibujo, [(1110, 700), (1180, 700), (1180, 470), (1240, 470)], discontinua=True, etiqueta="lógico")

    _texto(
        dibujo,
        50,
        1320,
        "Las notificaciones registran remitente, canal, estado, mensaje y destinatarios to/cc/bcc deduplicados.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1350,
        "Seguimiento de calidad enlaza solicitudes y eventos por source_id + source_event_id; request_id puede quedar sin FK.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1400,
        "CASCADE elimina eventos, ondas, copias, notificaciones y destinatarios al borrar su padre.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_bd_revisiones.png", optimize=True)
    return imagen.size


def _base_datos_senal_catalogos():
    ancho, alto = 1800, 1400
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    _texto(dibujo, 50, 28, "Esquema detallado · catálogo canónico y señal de picks", 30, True, AZUL)
    _texto(dibujo, 50, 68, "Tablas activas y reservadas del catálogo, junto a resultados persistentes de señal", 16, color=GRIS)
    _leyenda(dibujo, 1230, 24)

    _caja_auto(dibujo, 50, 130, 430, "jobs", [
        "PK id (UUID)", "status / progress", "period_start / period_end",
    ])
    _caja_auto(dibujo, 50, 340, 430, "catalog_events", [
        "PK id", "FK job_id → jobs", "source_id / event_id", "event_time / latitude / longitude",
        "depth_km / magnitude", "status / is_preferred",
    ], relleno=RELLENO_RESERVADO, borde="#7b8794", discontinua=True)
    _caja_auto(dibujo, 50, 690, 430, "stations", [
        "PK id", "FK job_id → jobs", "source_id / network / station", "channel / latitude / longitude",
        "status",
    ], relleno=RELLENO_RESERVADO, borde="#7b8794", discontinua=True)
    _caja_auto(dibujo, 50, 990, 430, "arrivals", [
        "PK id", "FK job_id → jobs", "source_id / event_id", "phase / pick_time / pick_status",
        "weight / residual",
    ], relleno=RELLENO_RESERVADO, borde="#7b8794", discontinua=True)

    _caja_auto(dibujo, 640, 130, 470, "waveform_availability", [
        "PK id", "FK job_id → jobs", "source_id / event_id", "network / station / channel",
        "window_start / window_end", "status",
    ], relleno=RELLENO_RESERVADO, borde="#7b8794", discontinua=True)
    _caja_auto(dibujo, 640, 430, 470, "picks_signal_results", [
        "PK id", "source_id / event_id", "fingerprint / rule_version", "estado / senal_n",
        "senal_estaciones / detalle", "analizado_en / actualizado_en",
    ])
    _caja_auto(dibujo, 640, 760, 470, "picks_signal_runs", [
        "PK id", "FK job_id → jobs", "FK created_by_id → users", "source_id / status / scope",
        "total / processed / con_senal", "sin_senal / sin_datos / errores",
    ])
    _caja_auto(dibujo, 640, 1080, 470, "picks_signal_run_items", [
        "PK id", "FK run_id → picks_signal_runs", "event_id / position", "status / error / analyzed_at",
    ])

    _caja_auto(dibujo, 1240, 130, 470, "users", [
        "PK id", "username", "role / active",
    ])
    _caja_auto(dibujo, 1240, 360, 470, "workspace/<job_id>/", [
        "catalogo/<source_id>/eventos.jsonl",
        "catalogo/<source_id>/arribos.jsonl",
        "catalogo/<source_id>/estaciones_sin_arribos.jsonl",
        "catalogo/<source_id>/disponibilidad.jsonl",
        "datos/ · resultados/ · paneles/",
        "revisiones/ · evidencia/ · plots/",
    ], relleno=RELLENO_ARCHIVO, borde="#7b8794")
    _caja_auto(dibujo, 1240, 700, 470, "Redis", [
        "cola de tareas Celery",
        "bandeja temporal de revisión",
        "TTL de 12 h para borradores de bandeja",
    ], relleno="#f7f7f4", borde="#7b8794", discontinua=True)

    _flecha(dibujo, [(480, 210), (560, 210), (560, 380), (640, 380)], etiqueta="1:N")
    _flecha(dibujo, [(480, 230), (580, 230), (580, 540), (640, 540)], etiqueta="1:N")
    _flecha(dibujo, [(480, 240), (600, 240), (600, 830), (640, 830)], etiqueta="1:N")
    _flecha(dibujo, [(480, 250), (560, 250), (560, 1110), (640, 1110)], etiqueta="1:N")
    _flecha(dibujo, [(1110, 810), (1170, 810), (1170, 1160), (1110, 1160)], etiqueta="1:N")
    _flecha(dibujo, [(1240, 250), (1170, 250), (1170, 480), (1110, 480)], etiqueta="1:N")
    _flecha(dibujo, [(1710, 460), (1750, 460), (1750, 620), (1110, 620)], discontinua=True, etiqueta="archivos")
    _flecha(dibujo, [(1710, 600), (1770, 600), (1770, 900), (1710, 900)], discontinua=True, etiqueta="metadatos")

    _texto(
        dibujo,
        50,
        1250,
        "Las tablas discontinuas (catalog_events, stations, arrivals, waveform_availability) están reservadas; el pipeline actual usa JSONL en workspace.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1280,
        "picks_signal_results se conserva por fuente y evento; picks_signal_runs agrupa ejecuciones y sus items.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1330,
        "Las claves lógicas entre archivos y tablas son source_id + event_id / source_event_id.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_bd_senal_catalogos.png", optimize=True)
    return imagen.size


def _esquema_workspace():
    ancho, alto = 1800, 1280
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    _texto(dibujo, 50, 28, "Workspace y metadatos de RCS Web", 30, True, AZUL)
    _texto(dibujo, 50, 68, "Qué se guarda en archivos y qué se referencia desde PostgreSQL", 16, color=GRIS)
    _leyenda(dibujo, 1230, 24)

    _caja_auto(dibujo, 50, 130, 700, "workspace/<job_id>/", [
        "datos/<fuente>/eventos.jsonl · arribos.jsonl · estaciones_sin_arribos.jsonl",
        "datos/<fuente>/tensores.jsonl · disponibilidad.jsonl · meta.json",
        "datos/atribucion_<fuente>.csv · cambios de preferencia",
        "resultados/indice.json · no_actualizados_<fuente>.csv",
        "resultados/repetidos_<fuente>.csv · resultados/indicios/",
        "paneles/catalogo_<fuente>.json · plots/paneles/<hash>.png",
        "revisiones/<report_id>.pdf|.docx · reportes y borradores",
        "revisiones/evidencia/<request_id>/<uuid>_<archivo>",
        "revisiones/correo_<id>.eml · correo de notificación",
    ], relleno=RELLENO_ARCHIVO, borde="#7b8794", tamano_titulo=21, tamano_campo=15)
    _caja_auto(dibujo, 850, 130, 430, "jobs · job_sources · job_steps", [
        "PK jobs.id (UUID)",
        "period_start / period_end / status",
        "job_sources: kind / format / role",
        "job_steps: script / status / log_path",
        "job_artifacts: tipo / ruta / size",
    ])
    _caja_auto(dibujo, 850, 430, 430, "review_requests · eventos", [
        "PK review_requests.id",
        "job_id / source_id / status",
        "report_path / report_name",
        "review_request_events.fila (JSON)",
        "evidencia: evidence_path / sha256",
    ])
    _caja_auto(dibujo, 850, 750, 430, "picks_signal · calidad", [
        "picks_signal_runs / run_items",
        "picks_signal_results por source_id/event_id",
        "event_cases · event_case_episodes",
        "event_case_observations",
    ])
    _caja_auto(dibujo, 1340, 130, 400, "Trazabilidad", [
        "source_id: fuente lógica",
        "source_event_id: identidad local",
        "event_id / event_id de fuente",
        "request_id / history",
        "audit_log / user_history",
    ], relleno="#f7fafc")
    _caja_auto(dibujo, 1340, 430, 400, "Reglas de relación", [
        "jobs.id → workspace/<job_id>/",
        "review_requests.job_id → job",
        "review_request_events.request_id → solicitud",
        "report_path / evidence_path → archivo",
        "source_id + source_event_id → evento",
    ], relleno="#f7fafc")

    _flecha(dibujo, [(750, 250), (850, 250)], etiqueta="job_id")
    _flecha(dibujo, [(750, 360), (810, 360), (810, 520), (850, 520)], etiqueta="report_path")
    _flecha(dibujo, [(750, 450), (810, 450), (810, 850), (850, 850)], etiqueta="metadatos")
    _flecha(dibujo, [(1280, 250), (1340, 250)], etiqueta="ids")
    _flecha(dibujo, [(1280, 520), (1340, 520)], etiqueta="rutas")
    _flecha(dibujo, [(1280, 850), (1320, 850), (1320, 330), (1340, 330)], discontinua=True)

    _texto(
        dibujo,
        50,
        980,
        "PostgreSQL no guarda los catálogos ni los resultados sísmicos: guarda el estado, los metadatos, las rutas y la trazabilidad.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1010,
        "El workspace es la fuente de verdad para eventos, arribos, resultados, mapas, informes y evidencia.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        1060,
        "Los archivos se pueden reconstruir o exportar; las tablas conservan qué trabajo los generó y quién los revisó.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "esquema_workspace.png", optimize=True)
    return imagen.size


def _flujo_datos():
    ancho, alto = 1800, 980
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    _texto(dibujo, 50, 28, "Flujo de datos de RCS Web", 30, True, AZUL)
    _texto(dibujo, 50, 68, "Fuentes externas, catálogo canónico, pipeline y salidas persistentes", 16, color=GRIS)

    _caja_auto(dibujo, 50, 160, 310, "Fuentes externas", [
        "Eventquery (CSV)",
        "SeisComp (CSV / catálogo)",
        "Seisan (select.out / HYP)",
        "Agencias y catálogos externos",
    ], relleno=RELLENO_ARCHIVO, borde="#7b8794")
    _caja_auto(dibujo, 440, 160, 320, "Adaptadores", [
        "normalizan formatos",
        "validan columnas y fechas",
        "resuelven metadatos de fuente",
        "escriben JSONL canónico",
    ])
    _caja_auto(dibujo, 840, 160, 340, "Catálogo canónico", [
        "workspace/<job>/catalogo/",
        "<source_id>/eventos.jsonl",
        "<source_id>/arribos.jsonl",
        "estaciones_sin_arribos.jsonl",
        "meta.json · disponibilidad",
    ], relleno=RELLENO_ARCHIVO, borde="#7b8794")
    _caja_auto(dibujo, 1260, 160, 470, "Pipeline y análisis", [
        "Celery + worker + core incorporado",
        "cruce, comparación y calidad",
        "indicios, picks y señal",
        "mapas y perfiles (workspace/plots)",
        "resultados y caché de paneles",
    ])
    _caja_auto(dibujo, 50, 560, 360, "Resultados y Paneles", [
        "resultados/indice.json",
        "no_actualizados_*.csv",
        "repetidos_*.csv",
        "paneles/catalogo_*.json",
        "plots/paneles/*.png",
    ], relleno=RELLENO_ARCHIVO, borde="#7b8794")
    _caja_auto(dibujo, 500, 560, 360, "Revisión y evidencia", [
        "review_requests · eventos",
        "reportes PDF/DOCX",
        "evidencia de cierre",
        "notificaciones y BCC",
        "historial y auditoría",
    ])
    _caja_auto(dibujo, 950, 560, 360, "PostgreSQL", [
        "users · roles · permisos",
        "jobs · fuentes · pasos · artefactos",
        "solicitudes y trazabilidad",
        "seguimiento de calidad",
        "picks_signal_runs / results",
    ])
    _caja_auto(dibujo, 1400, 560, 330, "Redis", [
        "cola Celery",
        "bandeja temporal",
        "TTL y estado de envío",
    ], relleno="#f7f7f4", borde="#7b8794", discontinua=True)

    _flecha(dibujo, [(360, 290), (440, 290)])
    _flecha(dibujo, [(760, 290), (840, 290)], etiqueta="normaliza")
    _flecha(dibujo, [(1180, 290), (1260, 290)], etiqueta="lee")
    _flecha(dibujo, [(1495, 360), (1495, 450), (230, 450), (230, 560)], etiqueta="escribe")
    _flecha(dibujo, [(1495, 430), (1495, 480), (680, 480), (680, 560)], etiqueta="resultados")
    _flecha(dibujo, [(1400, 700), (1310, 700)], etiqueta="metadatos")
    _flecha(dibujo, [(1260, 760), (1170, 760), (1170, 830), (230, 830), (230, 760)], discontinua=True, etiqueta="trazabilidad")
    _flecha(dibujo, [(1400, 760), (1310, 760)], discontinua=True, etiqueta="cola")

    _texto(
        dibujo,
        50,
        830,
        "El catálogo canónico y los resultados son archivos del workspace; PostgreSQL mantiene el estado y los vínculos entre trabajos, solicitudes y personas.",
        15,
        color=GRIS,
    )
    _texto(
        dibujo,
        50,
        860,
        "Redis se usa para la cola de tareas y la bandeja temporal; no reemplaza la persistencia del workspace ni de PostgreSQL.",
        15,
        color=GRIS,
    )
    imagen.save(IMG / "flujo_datos.png", optimize=True)
    return imagen.size


def main():
    IMG.mkdir(parents=True, exist_ok=True)
    print("esquema_bd.png", _base_datos_general())
    print("esquema_bd_trabajos.png", _base_datos_trabajos())
    print("esquema_bd_revisiones.png", _base_datos_revisiones())
    print("esquema_bd_senal_catalogos.png", _base_datos_senal_catalogos())
    print("esquema_workspace.png", _esquema_workspace())
    print("flujo_datos.png", _flujo_datos())
    print("esquema_catalogos.png", _catalogos())


if __name__ == "__main__":
    raise SystemExit(main())
