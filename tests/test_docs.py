"""Pruebas de consistencia de los manuales y sus exportaciones DOCX."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"


IMAGEN_RE = re.compile(
    r'^!\[[^\]]*\]\(([^)\s]+)(?:\s+"([^"]*)")?\)', re.MULTILINE
)


def _imagenes(markdown: str) -> list[str]:
    return [coincidencia[0] for coincidencia in IMAGEN_RE.findall(markdown)]


def _imagenes_con_titulo(markdown: str) -> list[tuple[str, str]]:
    return IMAGEN_RE.findall(markdown)


def test_manuales_markdown_y_assets_existen():
    for nombre in (
        "manual_usuario",
        "manual_tecnico",
        "guia_despliegue_prueba",
    ):
        ruta = DOCS / f"{nombre}.md"
        assert ruta.is_file()
        imagenes = _imagenes_con_titulo(ruta.read_text(encoding="utf-8"))
        assert imagenes, f"{nombre} debe incluir figuras"
        for imagen, titulo in imagenes:
            assert (DOCS / imagen).is_file(), f"Falta {imagen} en {nombre}"
            assert titulo.strip(), f"Falta leyenda para {imagen} en {nombre}"


def test_manuales_docx_incluyen_imagenes_y_indice_de_figuras():
    for nombre, minimo in (
        ("manual_usuario", 15),
        ("manual_tecnico", 8),
        ("guia_despliegue_prueba", 2),
    ):
        ruta = DOCS / f"{nombre}.docx"
        assert ruta.is_file()
        with zipfile.ZipFile(ruta) as archivo:
            nombres = archivo.namelist()
            assert "word/document.xml" in nombres
            imagenes = [
                item for item in nombres if item.startswith("word/media/")
            ]
            assert len(imagenes) >= minimo
            xml = archivo.read("word/document.xml").decode("utf-8")
        assert "Índice de figuras" in xml
        assert 'TOC \\h \\z \\c &quot;Figura&quot;' in xml
        assert xml.count("SEQ Figura") >= minimo
        assert xml.count('w:val="Caption"') >= minimo


def test_manual_tecnico_incluye_todas_las_tablas():
    import app.models  # noqa: F401
    from app.extensions import db

    texto = (DOCS / "manual_tecnico.md").read_text(encoding="utf-8")

    for tabla in db.metadata.tables:
        assert f"`{tabla}`" in texto, f"Falta la tabla {tabla} en el manual técnico"
    assert "`alembic_version`" in texto


def test_manual_tecnico_documenta_relaciones_y_catalogos():
    texto = (DOCS / "manual_tecnico.md").read_text(encoding="utf-8")

    assert "No hay tablas relacionales por fuente" in texto
    assert "catalogo/<source_id>/eventos.jsonl" in texto
    assert "UNIQUE (`job_id`, `kind`)" in texto
    assert "UNIQUE (job_id, source_id, event_id)" in texto
    assert "SET NULL" in texto
    assert "CASCADE" in texto


def test_esquemas_de_datos_cubren_todas_las_tablas():
    import app.models  # noqa: F401
    from app.extensions import db
    from scripts import generar_esquema_bd

    tablas = set(db.metadata.tables)
    cubiertas = set().union(*generar_esquema_bd.DIAGRAMAS_DETALLE.values())
    assert tablas <= cubiertas, f"Tablas sin diagrama: {tablas - cubiertas}"

    for nombre in (
        "esquema_bd.png",
        "esquema_bd_trabajos.png",
        "esquema_bd_revisiones.png",
        "esquema_bd_senal_catalogos.png",
        "esquema_workspace.png",
        "flujo_datos.png",
        "esquema_catalogos.png",
    ):
        ruta = DOCS / "img" / nombre
        assert ruta.is_file(), nombre
        assert ruta.stat().st_size > 20_000, nombre


def test_manuales_usan_el_vocabulario_de_cruce_eventquery():
    usuario = (DOCS / "manual_usuario.md").read_text(encoding="utf-8")
    tecnico = (DOCS / "manual_tecnico.md").read_text(encoding="utf-8")

    assert "Con cruce con la referencia" in usuario
    assert "Cruce / publicación" in usuario
    assert "**Publicados:**" not in usuario
    assert "cruce_eventquery" in tecnico
    assert "soluciones_con_cruce" in tecnico
    assert "eventos_referencia" in tecnico
    assert "publicados_referencia" not in tecnico
    assert "publicados_locales" not in tecnico

    with zipfile.ZipFile(DOCS / "manual_usuario.docx") as archivo:
        xml = archivo.read("word/document.xml").decode("utf-8")
    assert "Con cruce con la referencia" in xml
    assert "Cruce / publicación" in xml


def test_guia_despliegue_prueba_existe_y_tiene_anexo():
    markdown = DOCS / "guia_despliegue_prueba.md"
    docx = DOCS / "guia_despliegue_prueba.docx"
    assert markdown.is_file()
    assert docx.is_file()
    with zipfile.ZipFile(docx) as archivo:
        xml = archivo.read("word/document.xml").decode("utf-8")
    assert "rcswebtest" in xml
    assert "Anexo A" in xml
    assert "Actualizar la app de prueba" in xml
