"""Pruebas del catálogo de minas y de la referencia geográfica."""

from __future__ import annotations

import csv

from app.services import minas

COLUMNAS = (
    "nombre",
    "lat",
    "lon",
    "pais",
    "region",
    "comuna",
    "tipo",
    "estado",
    "empresa",
    "recurso",
    "fuente",
    "id_origen",
    "nombre_fuente",
    "dist_frontera_km",
)


def _fila(nombre: str, lat: float, lon: float, **extra) -> dict:
    fila = {
        "nombre": nombre,
        "lat": lat,
        "lon": lon,
        "pais": "Chile",
        "region": "Atacama",
        "comuna": "Diego de Almagro",
        "tipo": "Rajo abierto",
        "estado": "Activa",
        "empresa": "Minera de prueba",
        "recurso": "Oro",
        "fuente": "SERNAGEOMIN 2020",
        "id_origen": "1",
        "nombre_fuente": nombre.upper(),
        "dist_frontera_km": "",
    }
    fila.update(extra)
    return fila


def _escribir(ruta, filas) -> None:
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas)


def _configurar(app, ruta) -> None:
    app.config["RCS_MINAS_CSV"] = str(ruta)
    minas.limpiar_cache()


def test_mina_mas_cercana_distancia_y_direccion(app, tmp_path):
    ruta = tmp_path / "minas.csv"
    _escribir(
        ruta,
        [
            _fila("La Coipa", -29.99, -70.99),
            _fila("Lejana", -30.5, -71.5),
        ],
    )
    _configurar(app, ruta)

    mina = minas.mina_cercana(-30.0, -71.0, 10.0)

    assert mina is not None
    assert mina["nombre"] == "La Coipa"
    assert mina["direccion"] == "NE"
    assert 1.4 <= mina["distancia_km"] <= 1.6
    assert "La Coipa" in mina["texto"]
    assert "NE" in mina["texto"]
    assert "SERNAGEOMIN 2020" in mina["tooltip"]
    assert mina["pais"] == "Chile"


def test_mina_respeta_profundidad_y_faltantes(app, tmp_path):
    ruta = tmp_path / "minas.csv"
    _escribir(ruta, [_fila("La Coipa", -29.99, -70.99)])
    _configurar(app, ruta)

    assert minas.mina_cercana(-30.0, -71.0, 40.0) is not None
    assert minas.mina_cercana(-30.0, -71.0, 40.1) is None
    assert minas.mina_cercana(-30.0, -71.0, None) is None
    assert minas.mina_cercana(-30.0, -71.0, "") is None
    assert minas.mina_cercana(-30.0, -71.0, "10,5") is not None


def test_mina_fuera_del_radio_no_aparece(app, tmp_path):
    ruta = tmp_path / "minas.csv"
    _escribir(ruta, [_fila("Lejana", -31.0, -71.0)])
    _configurar(app, ruta)

    assert minas.mina_cercana(-30.0, -71.0, 10.0) is None


def test_mina_elige_la_mas_cercana_entre_celdas(app, tmp_path):
    ruta = tmp_path / "minas.csv"
    _escribir(
        ruta,
        [
            _fila("Cercana", -30.001, -71.001),
            _fila("Menos cercana", -30.2, -71.2),
        ],
    )
    _configurar(app, ruta)

    mina = minas.mina_cercana(-30.0, -71.0, 10.0)

    assert mina is not None
    assert mina["nombre"] == "Cercana"


def test_catalogo_ausente_no_falla(app, tmp_path):
    _configurar(app, tmp_path / "no_existe.csv")

    assert minas.cargar() == []
    assert minas.mina_cercana(-30.0, -71.0, 10.0) is None
