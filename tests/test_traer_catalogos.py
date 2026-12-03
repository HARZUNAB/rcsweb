"""Pruebas de diagnóstico de la conexión SSH de catálogos."""

from __future__ import annotations

from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


def _conexion(monkeypatch, salida: str):
    monkeypatch.syspath_prepend(str(RAIZ / "core"))
    import traer_catalogos

    conexion = traer_catalogos.Conexion("secreto")
    conexion._ultima_salida = salida
    return conexion


def test_error_ssh_distingue_credenciales(monkeypatch):
    conexion = _conexion(
        monkeypatch,
        "sysopr@host: Permission denied (publickey,password).",
    )

    with pytest.raises(RuntimeError, match="rechazó el usuario"):
        conexion._error_ssh()


def test_error_ssh_distingue_red(monkeypatch):
    conexion = _conexion(monkeypatch, "ssh: connect to host x port 22: refused")

    with pytest.raises(RuntimeError, match="Verifique la red"):
        conexion._error_ssh()
