"""Captura las pantallas de la interfaz usadas en los manuales.

Requiere Playwright y un navegador Chromium/Chrome disponibles en el entorno
de desarrollo. No forma parte de la ejecución normal de la aplicación.

Uso:
    RCS_CAPTURA_USUARIO=admin RCS_CAPTURA_CLAVE=... \
        .venv/bin/python scripts/capturar_manual.py --url http://127.0.0.1:8000

Las capturas se guardan en ``docs/img`` con nombres estables usados por los
manuales. El trabajo, la fuente y el catálogo se pueden indicar por parámetro;
si no se indica el trabajo, se usa el primero visible en el panel.
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
IMG = RAIZ / "docs" / "img"
VIEWPORT = {"width": 1440, "height": 900}


def _chrome() -> str | None:
    for ruta in (
        os.environ.get("RCS_CAPTURA_CHROME", ""),
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ):
        if ruta and Path(ruta).is_file():
            return ruta
    return None


def _login(page: Page, url: str, usuario: str, clave: str) -> None:
    page.goto(f"{url}/login", wait_until="networkidle")
    page.fill("#username", usuario)
    page.fill("#password", clave)
    page.click("#submit")
    page.wait_for_load_state("networkidle")


def _ir(page: Page, url: str, espera: int = 400) -> None:
    page.goto(url, wait_until="networkidle")
    page.wait_for_timeout(espera)


def _capturar(page: Page, nombre: str, full_page: bool = False) -> None:
    destino = IMG / nombre
    page.screenshot(path=str(destino), full_page=full_page)
    print(f"captura: {destino.relative_to(RAIZ)}")


def _descubrir_trabajo(page: Page, url: str) -> str:
    _ir(page, f"{url}/")
    enlace = page.locator('a[href^="/jobs/"]').first
    href = enlace.get_attribute("href") or ""
    if not href:
        raise RuntimeError("No se encontró un trabajo visible para capturar.")
    return href.split("?")[0]


def _capturar_principal(
    page: Page,
    url: str,
    trabajo: str,
    fuente: str,
    catalogo: str,
) -> None:
    _ir(page, f"{url}/solicitudes/nueva")
    _capturar(page, "solicitud.png", full_page=True)

    _ir(page, f"{url}{trabajo}/descargas")
    _capturar(page, "descarga.png")

    _ir(page, f"{url}{trabajo}")
    _capturar(page, "trabajo.png")

    _ir(page, f"{url}{trabajo}/resultados/no-publicados?fuente={fuente}")
    _capturar(page, "resultados.png")

    _ir(page, f"{url}{trabajo}/catalogos?catalogo={catalogo}")
    _capturar(page, "catalogos.png")

    # Paneles y detalle de grupo. Se busca un grupo con solicitudes para que
    # la captura muestre la columna y los resúmenes de estado.
    _ir(page, f"{url}{trabajo}/paneles?dataset=catalogo_eventquery", espera=2200)
    filas = page.locator(".fila-panel")
    fila_grupo = None
    for indice in range(filas.count()):
        candidata = filas.nth(indice)
        celda = candidata.locator('[data-campo="solicitudes"]')
        if celda.count() and celda.inner_text().strip() not in ("", "—"):
            fila_grupo = candidata
            break
    if fila_grupo is None and filas.count():
        fila_grupo = filas.first
    enlace_grupo = ""
    if fila_grupo is not None:
        enlace = fila_grupo.locator("a[data-ver-grupo]")
        if enlace.count():
            enlace_grupo = enlace.first.get_attribute("href") or ""
        fila_grupo.click()
        page.wait_for_timeout(1200)
    alto = min(page.evaluate("document.body.scrollHeight"), 1250)
    page.screenshot(
        path=str(IMG / "paneles.png"),
        clip={"x": 0, "y": 0, "width": VIEWPORT["width"], "height": alto},
    )
    print("captura: docs/img/paneles.png")
    if enlace_grupo:
        _ir(page, f"{url}{enlace_grupo}", espera=2200)
        _capturar(page, "paneles_grupo.png", full_page=True)

    # Detalle de evento, perfil y revisión de estaciones.
    _ir(page, f"{url}{trabajo}")
    enlace_detalle = page.locator(
        'a[href*="/resultados/catalogos/"]'
    ).first.get_attribute("href")
    if enlace_detalle:
        _ir(page, f"{url}{enlace_detalle}", espera=1800)
        planta = page.locator("#planta-perfil").first
        if planta.count():
            planta.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            planta.screenshot(path=str(IMG / "detalle.png"))
            print("captura: docs/img/detalle.png")
        perfil = page.locator("#perfil-detalle").first
        if perfil.count():
            perfil.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            _capturar(page, "detalle_perfil.png")
        estaciones = page.locator(
            'h2:has-text("REVISIÓN DE ESTACIONES")'
        ).first
        if estaciones.count():
            estaciones.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            _capturar(page, "estaciones.png")

    # Modal de soluciones alternativas.
    _ir(page, f"{url}{trabajo}/indicios", espera=800)
    comparar = page.get_by_text("Comparar soluciones").first
    if comparar.count():
        comparar.click()
        page.wait_for_timeout(900)
        modal = page.locator(".modal.show .modal-content").first
        if modal.count():
            modal.screenshot(path=str(IMG / "solucion_alternativa.png"))
            print("captura: docs/img/solucion_alternativa.png")
            page.keyboard.press("Escape")

    # Revisiones agrupadas y detalle.
    _ir(page, f"{url}/revisiones")
    grupo = page.locator("details.grupo-revisiones").first
    if grupo.count():
        grupo.locator("summary").click()
        page.wait_for_timeout(300)
    _capturar(page, "revisiones_listado.png", full_page=True)
    enlace_revision = page.locator('a[href^="/revisiones/"]').first
    href_revision = enlace_revision.get_attribute("href")
    if href_revision:
        _ir(page, f"{url}{href_revision}", espera=800)
        _capturar(page, "revisiones_detalle.png")

    # Glosario y perfil.
    _ir(page, f"{url}/ayuda", espera=500)
    termino = page.locator("#termino-revision_trabajo_agrupado").first
    if termino.count():
        termino.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
    _capturar(page, "ayuda_glosario.png")

    _ir(page, f"{url}/perfil")
    _capturar(page, "perfil.png")

    _ir(page, f"{url}/admin/usuarios")
    _capturar(page, "usuarios.png")


def _capturar_alertas(
    browser,
    url: str,
    usuario: str,
    clave: str,
) -> None:
    contexto = browser.new_context(viewport=VIEWPORT)
    page = contexto.new_page()
    _login(page, url, usuario, clave)
    _ir(page, f"{url}/perfil", espera=600)
    _capturar(page, "perfil_alertas.png")
    contexto.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--usuario", default=os.environ.get("RCS_CAPTURA_USUARIO", "admin")
    )
    parser.add_argument(
        "--clave", default=os.environ.get("RCS_CAPTURA_CLAVE", "")
    )
    parser.add_argument("--trabajo", default="")
    parser.add_argument("--fuente", default="seiscomp")
    parser.add_argument("--catalogo", default="seiscomp")
    parser.add_argument(
        "--usuario-alertas",
        default=os.environ.get("RCS_CAPTURA_USUARIO_ALERTAS", ""),
    )
    parser.add_argument(
        "--clave-alertas",
        default=os.environ.get("RCS_CAPTURA_CLAVE_ALERTAS", ""),
    )
    args = parser.parse_args()
    if not args.clave:
        raise SystemExit("Indique RCS_CAPTURA_CLAVE o --clave.")
    url = args.url.rstrip("/")

    with sync_playwright() as playwright:
        opciones = {"headless": True, "args": ["--no-sandbox"]}
        ejecutable = _chrome()
        if ejecutable:
            opciones["executable_path"] = ejecutable
        browser = playwright.chromium.launch(**opciones)

        # Login sin sesión.
        contexto_login = browser.new_context(viewport=VIEWPORT)
        page_login = contexto_login.new_page()
        _ir(page_login, f"{url}/login")
        _capturar(page_login, "login.png")
        contexto_login.close()

        contexto = browser.new_context(viewport=VIEWPORT)
        page = contexto.new_page()
        _login(page, url, args.usuario, args.clave)
        _ir(page, f"{url}/")
        _capturar(page, "panel.png")

        trabajo = args.trabajo
        if not trabajo:
            trabajo = _descubrir_trabajo(page, url)
        elif not trabajo.startswith("/"):
            trabajo = f"/jobs/{trabajo}"
        if not re.match(r"^/jobs/[^/]+$", trabajo):
            raise SystemExit("El trabajo debe ser un UUID o ruta /jobs/<id>.")

        _capturar_principal(
            page,
            url,
            trabajo,
            args.fuente,
            args.catalogo,
        )
        contexto.close()

        if args.usuario_alertas and args.clave_alertas:
            _capturar_alertas(
                browser,
                url,
                args.usuario_alertas,
                args.clave_alertas,
            )
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
