"""Pruebas de la mina cercana en mapas y en el PNG del informe."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from app.services import plot_cli, plots  # noqa: E402


def test_altitud_en_perfil_interpola_topo():
    perfil = {"topo_p": [0, 100], "topo_alt": [0, 2000]}

    assert plots.altitud_en_perfil(perfil, 50) == 1.0
    assert plots.altitud_en_perfil(perfil, None) == 0.0
    assert plots.altitud_en_perfil(None, 50) == 0.0
    assert plots.altitud_en_perfil({}, 50) == 0.0


def test_altitud_en_perfil_acepta_arreglos_numpy():
    perfil = {
        "topo_p": np.array([0.0, 100.0]),
        "topo_alt": np.array([0.0, 2000.0]),
    }

    assert plots.altitud_en_perfil(perfil, 50) == 1.0
    assert plots.altitud_en_perfil(perfil, None) == 0.0


def test_mina_para_mapa_proyecta_al_perfil(monkeypatch):
    mina = {"nombre": "Mina Test", "lat": -30.0, "lon": -71.0}
    perfil = {"topo_p": [0, 100], "topo_alt": [0, 2000]}
    monkeypatch.setattr(plots.minas, "mina_cercana", lambda *a, **k: mina)
    monkeypatch.setattr(plots, "_perfiles", lambda: [])
    monkeypatch.setattr(
        plots, "_asignar", lambda eventos, perfiles: (eventos, perfil)
    )
    monkeypatch.setattr(
        plots, "proyectar_en_perfil", lambda *a, **k: (2.0, 50.0)
    )

    resultado = plots._mina_para_mapa(
        [
            {
                "rol": "local",
                "latitud": -30.0,
                "longitud": -71.0,
                "prof": 10.0,
            }
        ]
    )

    assert resultado is not None
    assert resultado["along_km"] == 50.0
    assert resultado["perp_km"] == 2.0
    assert resultado["altitud_km"] == 1.0


def test_generar_mapa_pasa_la_mina_al_renderizador(
    app, tmp_path, monkeypatch
):
    mina = {"nombre": "Mina Test", "lat": -30.0, "lon": -71.0}
    monkeypatch.setattr(
        plots,
        "_eventos",
        lambda *a, **k: [
            {
                "rol": "local",
                "latitud": -30.0,
                "longitud": -71.0,
                "prof": 10.0,
            }
        ],
    )
    monkeypatch.setattr(plots, "_perfiles", lambda: [])
    monkeypatch.setattr(
        plots, "_asignar", lambda eventos, perfiles: (eventos, None)
    )
    monkeypatch.setattr(
        plots.minas, "mina_cercana", lambda *a, **k: dict(mina)
    )
    capturado = {}

    def falsa_renderizacion(*args, **kwargs):
        capturado.update(kwargs)
        return b"png"

    monkeypatch.setattr(
        plots, "_renderizar_core", falsa_renderizacion
    )

    resultado = plots.generar_mapa(
        tmp_path,
        "catalogos",
        "seiscomp",
        "datos/seiscomp_parametros.csv",
        [],
        0,
    )

    assert resultado == b"png"
    assert capturado["mina"]["nombre"] == "Mina Test"


def test_dibujar_mina_en_planta_y_perfil():
    figura, (ax_planta, ax_perfil) = plt.subplots(1, 2)
    mina = {
        "nombre": "Mina Test",
        "lat": -30.0,
        "lon": -71.0,
        "along_km": 50.0,
        "altitud_km": 1.0,
    }

    plot_cli._dibujar_mina(figura, mina)

    assert len(ax_planta.collections) == 1
    assert len(ax_perfil.collections) == 1
    assert any(
        "Mina Test" in texto.get_text() for texto in ax_planta.texts
    )
    assert any(
        "Mina Test" in texto.get_text() for texto in ax_perfil.texts
    )
    plt.close(figura)
