"""Validación del fixture de ejemplos visuales para calibrar señal."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "senal_calibracion.json"


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_fixture_calibracion_tiene_estructura_valida():
    datos = _fixture()
    assert datos["version"] == 1
    assert "clara_p_s" in datos["etiquetas"]
    assert "clara_p" in datos["etiquetas"]
    assert "clara_s" in datos["etiquetas"]
    assert "dudosa" in datos["etiquetas"]
    assert "no_identificable" in datos["etiquetas"]
    assert "sin_senal" in datos["etiquetas"]
    assert "no implica ausencia física" in datos["etiquetas"]["sin_senal"]
    fechas = [evento["fecha_hora"] for evento in datos["eventos"]]
    assert len(fechas) == len(set(fechas))
    total = 0
    for evento in datos["eventos"]:
        assert evento["fecha_hora"]
        assert evento["fuente"] == "seiscomp"
        assert evento["estaciones"]
        for estacion in evento["estaciones"]:
            assert estacion["codigo"]
            assert estacion["etiqueta"] in datos["etiquetas"]
            total += 1
    assert total >= 146


def test_fixture_calibracion_incluye_casos_conocidos():
    datos = _fixture()
    por_fecha = {
        evento["fecha_hora"]: {
            estacion["codigo"]: estacion["etiqueta"]
            for estacion in evento["estaciones"]
        }
        for evento in datos["eventos"]
    }
    assert por_fecha["2026-12-02 20:58:56"]["PB01"] == "clara_p_s"
    assert por_fecha["2026-12-02 20:58:56"]["PB16"] == "sin_senal"
    assert por_fecha["2026-12-02 20:58:56"]["PB08"] == "clara_p_s"
    assert por_fecha["2026-12-02 20:58:56"]["A13F"] == "no_identificable"
    assert por_fecha["2026-12-02 20:58:56"]["PB22"] == "no_identificable"
    assert por_fecha["2026-12-02 20:58:56"]["TA03"] == "menos_clara"
    assert por_fecha["2026-12-02 14:22:20"]["GO01"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["A14F"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["A16P"] == "no_encontrada"
    assert por_fecha["2026-11-19 12:00:24"]["GO02"] == "clara_p_s"
    assert por_fecha["2026-11-19 12:00:24"]["A13F"] == "no_identificable"
    assert por_fecha["2026-11-19 12:00:24"]["PB03"] == "menos_clara"
    assert por_fecha["2026-11-19 12:00:24"]["PB15"] == "clara_p_s"
    assert por_fecha["2026-11-19 12:00:24"]["PB22"] == "no_identificable"
    assert por_fecha["2026-11-28 15:16:58"]["GO02"] == "clara_p_s"
    assert por_fecha["2026-11-28 15:16:58"]["PB15"] == "clara_p_s"
    assert por_fecha["2026-12-03 15:53:29"]["BO01"] == "clara_p_s"
    assert por_fecha["2026-12-09 02:55:19"]["A15F"] == "no_identificable"
    assert por_fecha["2026-12-09 02:55:19"]["PB19"] == "menos_clara"
    assert por_fecha["2026-12-09 02:55:19"]["PSGCX"] == "menos_clara"
    assert por_fecha["2026-12-10 08:55:24"]["MT03"] == "sin_senal"
    assert por_fecha["2026-12-10 08:55:24"]["A32C"] == "clara_p_s"
    assert por_fecha["2026-12-10 08:55:24"]["C21O"] == "menos_clara"
    assert por_fecha["2026-12-10 08:55:24"]["VCA"] == "menos_clara"
    assert por_fecha["2026-12-01 04:31:19"]["C15O"] == "clara_p_s"
    assert por_fecha["2026-12-01 04:31:19"]["A26C"] == "clara_p_s"
    assert por_fecha["2026-12-01 04:31:19"]["C26O"] == "clara_p_s"
    assert por_fecha["2026-12-01 04:31:19"]["VCA"] == "clara_p_s"
    assert por_fecha["2026-12-01 04:31:19"]["A04C"] == "dudosa"
    assert por_fecha["2026-12-01 04:31:19"]["V06A"] == "no_identificable"
    assert por_fecha["2026-12-01 04:31:19"]["R27M"] == "no_identificable"
    assert por_fecha["2026-12-02 20:58:56"]["A16F"] == "no_identificable"
    assert por_fecha["2026-12-02 20:58:56"]["A16P"] == "no_encontrada"
    assert por_fecha["2026-12-02 20:58:56"]["A09P"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["T16A"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["A06F"] == "no_identificable"
    assert por_fecha["2026-11-19 12:00:24"]["A21C"] == "no_identificable"
    assert por_fecha["2026-11-20 13:05:02"]["M08L"] == "no_identificable"
    assert por_fecha["2026-11-20 13:05:02"]["ML03"] == "menos_clara"
    assert por_fecha["2026-11-20 13:05:02"]["M15L"] == "menos_clara"
    assert por_fecha["2026-12-02 14:22:20"]["T10A"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["T14A"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["T09A"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["PX02"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["GO01"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["T16A"] == "no_identificable"
    assert por_fecha["2026-12-02 14:22:20"]["A18P"] == "no_identificable"
