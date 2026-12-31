"""Pruebas de las métricas de correlación de estaciones sin arribos."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from core import correlacion, disponibilidad


def test_parse_stream_acepta_localizacion_vacia():
    assert correlacion.parse_stream("CX.HMBCX..HHZ") == (
        "CX",
        "HMBCX",
        "",
        "HHZ",
    )
    with pytest.raises(correlacion.ErrorCorrelacion):
        correlacion.parse_stream("CX.HMBCX")


def test_media_movil_y_sta_lta_detectan_un_pulso():
    fs = 100.0
    rng = np.random.default_rng(7)
    datos = rng.normal(0, 0.01, int(20 * fs))
    datos[int(12 * fs) : int(13 * fs)] += 1.0
    ratio = correlacion.sta_lta_ratio(datos, fs, 0.5, 10.0)
    maximo, instante = correlacion.max_sta_lta(
        ratio,
        inicio=0.0,
        fs=fs,
        desde=11.0,
        hasta=14.0,
    )
    assert maximo is not None and maximo > 3.0
    assert instante is not None and 12.0 <= instante <= 13.0


def test_correlacion_max_encuentra_el_lag():
    fs = 100.0
    rng = np.random.default_rng(11)
    n_ref = 400
    max_lag = 2.0
    muestras_lag = int(max_lag * fs)
    t = np.arange(n_ref) / fs
    ref = np.sin(2 * np.pi * 6.0 * t) * np.hanning(n_ref)
    cand = rng.normal(0, 0.02, n_ref + 2 * muestras_lag)
    desplazamiento = int(0.4 * fs)
    inicio = muestras_lag + desplazamiento
    cand[inicio : inicio + n_ref] += ref * 2.0
    cc, lag = correlacion.correlacion_max(ref, cand, fs, max_lag)
    assert cc is not None and cc > 0.99
    assert lag is not None and abs(lag - 0.4) < 0.02


def test_racha_sobre_umbral_mide_la_racha_del_pico():
    ratio = np.array([0.0, 0.0, 4.0, 5.0, 4.5, 0.0, 0.0, 0.0])
    duracion = correlacion.racha_sobre_umbral(
        ratio,
        inicio=0.0,
        fs=100.0,
        umbral=3.0,
        desde=0.0,
        hasta=0.08,
    )
    assert abs(duracion - 0.03) < 1e-9


def test_clasificar_exige_persistencia():
    corta, _ = correlacion.clasificar(
        cc_max=0.2,
        lag_s=0.0,
        sta_lta=10.0,
        cc_min=0.5,
        sta_lta_min=3.0,
        lag_max_s=5.0,
        sta_lta_racha_s=0.1,
        sta_lta_persistencia_s=0.3,
    )
    larga, _ = correlacion.clasificar(
        cc_max=0.2,
        lag_s=0.0,
        sta_lta=10.0,
        cc_min=0.5,
        sta_lta_min=3.0,
        lag_max_s=5.0,
        sta_lta_racha_s=0.5,
        sta_lta_persistencia_s=0.3,
    )
    assert corta == correlacion.CLASIFICACION_SIN_SENAL
    assert larga == correlacion.CLASIFICACION_SENAL


def test_clasificar_distingue_los_estados():
    podria, _ = correlacion.clasificar(
        cc_max=0.8,
        lag_s=0.2,
        sta_lta=4.0,
        cc_min=0.5,
        sta_lta_min=3.0,
        lag_max_s=5.0,
    )
    senal, _ = correlacion.clasificar(
        cc_max=0.2,
        lag_s=0.2,
        sta_lta=4.0,
        cc_min=0.5,
        sta_lta_min=3.0,
        lag_max_s=5.0,
    )
    debil, _ = correlacion.clasificar(
        cc_max=0.8,
        lag_s=0.2,
        sta_lta=1.0,
        cc_min=0.5,
        sta_lta_min=3.0,
        lag_max_s=5.0,
    )
    sin_senal, _ = correlacion.clasificar(
        cc_max=0.2,
        lag_s=0.2,
        sta_lta=1.0,
        cc_min=0.5,
        sta_lta_min=3.0,
        lag_max_s=5.0,
    )
    assert podria == correlacion.CLASIFICACION_PODRIA
    assert senal == correlacion.CLASIFICACION_SENAL
    assert debil == correlacion.CLASIFICACION_DEBIL
    assert sin_senal == correlacion.CLASIFICACION_SIN_SENAL


def test_correlacion_max_rechaza_ventana_corta():
    cc, lag = correlacion.correlacion_max(
        np.ones(100),
        np.ones(50),
        fs=100.0,
        max_lag_s=2.0,
    )
    assert cc is None
    assert lag is None


def test_leer_scart_usa_stdout_para_el_recordstream(monkeypatch):
    llamadas = []

    class _Stream:
        def __len__(self):
            return 1

    class _Obspy:
        def read(self, *args, **kwargs):
            return _Stream()

    def falso_run(comando, **kwargs):
        llamadas.append(comando)
        if "-d" in comando:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")
        return SimpleNamespace(returncode=0, stdout=b"mseed", stderr=b"")

    monkeypatch.setattr(correlacion, "_obspy", lambda: _Obspy())
    monkeypatch.setattr(correlacion.subprocess, "run", falso_run)
    monkeypatch.setattr(
        disponibilidad, "ruta_scart", lambda: "/usr/bin/scart"
    )
    monkeypatch.setattr(disponibilidad, "raiz_sds", lambda: "/sds")
    monkeypatch.setattr(
        disponibilidad,
        "recordstream",
        lambda: "combined://slink/host:18000",
    )

    traza = correlacion._leer_scart("CX.HMBCX..HHZ", 0.0, 1.0)

    assert traza is not None
    assert len(llamadas) == 2
    assert llamadas[0][:3] == ["/usr/bin/scart", "-d", "/sds"]
    assert llamadas[1][:4] == [
        "/usr/bin/scart",
        "-I",
        "combined://slink/host:18000",
        "--stdout",
    ]


def test_analizar_calcula_s_y_sp_observado(monkeypatch):
    from datetime import UTC, datetime

    fs = 100.0
    base = datetime(2026, 1, 1, tzinfo=UTC).timestamp()
    n = int(60 * fs)
    rng = np.random.default_rng(5)
    datos = rng.normal(0, 0.01, n)
    for centro in (10.0, 20.0, 40.0):
        inicio = int((centro - 0.2) * fs)
        fin = int((centro + 1.0) * fs)
        datos[inicio:fin] += 1.0

    def falso_leer(stream, desde, hasta, fs_pedido, banda):
        return {
            "datos": datos,
            "inicio": base,
            "fs": fs_pedido,
            "stream": stream,
        }

    monkeypatch.setattr(correlacion, "_leer_ventana", falso_leer)
    payload = {
        "reference": {
            "stream": "CX.REF..HHZ",
            "pick_time": "2026-01-01T00:00:10+00:00",
            "distance_km": 10.0,
        },
        "candidates": [
            {
                "stream": "CX.CAND..HHZ",
                "station": "AVAIL CX.CAND..HHZ",
                "distance_km": 100.0,
                "expected_time": "2026-01-01T00:00:20+00:00",
                "expected_s_time": "2026-01-01T00:00:40+00:00",
            }
        ],
        "band": [1.0, 10.0],
        "fs": fs,
    }

    resultado = correlacion.analizar(payload)
    item = resultado["resultados"][0]

    assert item["s_sta_lta_max"] is not None
    assert item["s_sta_lta_max"] > 3.0
    assert item["s_p_esperado_s"] == 20.0
    assert abs(item["s_p_observado_s"] - 20.0) < 2.0
    espectral = item["espectral"]
    assert espectral["p_snr_db"] is not None
    assert espectral["p_entropia"] is not None
    assert espectral["s_snr_db"] is not None
    assert espectral["coherencia_ref"] is not None
    assert 0.0 <= espectral["coherencia_ref"] <= 1.0
    assert espectral["ruido_valido"] is True
    assert espectral["ruido_potencia"] is not None
    assert espectral["ruido_planitud"] is not None
    assert espectral["ruido_entropia"] is not None
    assert espectral["ruido_muestras"] is not None
    assert 0.0 <= espectral["ruido_planitud"] <= 1.0


def test_metricas_espectrales_distinguen_pulso_y_ruido():
    fs = 100.0
    rng = np.random.default_rng(17)
    ruido = rng.normal(0.0, 0.01, int(8 * fs))
    t = np.arange(int(4 * fs)) / fs
    pulso = np.exp(-t / 1.2) * (
        np.sin(2 * np.pi * 3.0 * t)
        + 0.6 * np.sin(2 * np.pi * 6.0 * t)
        + 0.3 * np.sin(2 * np.pi * 9.0 * t)
    )
    m_ruido = correlacion.metricas_espectrales(ruido, fs, (1.0, 10.0))
    m_pulso = correlacion.metricas_espectrales(pulso, fs, (1.0, 10.0))

    assert m_ruido is not None and m_pulso is not None
    assert m_pulso["potencia"] > m_ruido["potencia"] * 100
    assert 0.0 <= m_pulso["entropia"] <= 1.0
    assert 0.0 <= m_pulso["planitud"] <= 1.0
    assert 1.0 <= m_pulso["frecuencia_dominante_hz"] <= 10.0
    assert m_pulso["ancho_banda_hz"] > 0.0


def test_metricas_espectrales_usan_traza_ancha_y_tiempos_esperados():
    fs = 100.0
    n = int(30 * fs)
    rng = np.random.default_rng(31)
    datos = rng.normal(0.0, 0.01, n)
    t = np.arange(n) / fs
    for centro in (10.0, 20.0):
        i = int((centro - 0.2) * fs)
        j = int((centro + 3.0) * fs)
        tt = t[i:j] - centro
        datos[i:j] += np.exp(-np.maximum(tt, 0.0) / 1.0) * (
            np.sin(2 * np.pi * 3.0 * tt)
            + 0.5 * np.sin(2 * np.pi * 6.0 * tt)
        )
    traza = {
        "datos": np.zeros(n),
        "datos_anchos": datos,
        "inicio": 0.0,
        "fs": fs,
        "stream": "CX.PRUEBA..HHZ",
    }
    espectral = correlacion._metricas_espectrales_candidato(
        traza,
        None,
        None,
        esperado=10.0,
        esperado_s=20.0,
        sta_time=12.0,
        s_sta_time=22.0,
        fs=fs,
        banda=(1.0, 10.0),
        max_lag_s=5.0,
        lag_s=None,
    )

    assert espectral["p_snr_db"] is not None
    assert espectral["p_snr_db"] > 0
    assert espectral["s_snr_db"] is not None
    assert espectral["s_snr_db"] > 0
    assert espectral["p_frecuencia_dominante_hz"] is not None


def test_coherencia_espectral_compara_referencia_y_ruido():
    fs = 100.0
    rng = np.random.default_rng(23)
    t = np.arange(int(8 * fs)) / fs
    ref = np.exp(-t / 1.5) * (
        np.sin(2 * np.pi * 2.0 * t) + np.sin(2 * np.pi * 4.0 * t)
    )
    ruido = rng.normal(0.0, 0.5, ref.size)

    coh_igual, sim_igual = correlacion._coherencia_espectral(
        ref, ref, fs, (1.0, 10.0)
    )
    coh_ruido, sim_ruido = correlacion._coherencia_espectral(
        ref, ruido, fs, (1.0, 10.0)
    )

    assert coh_igual == pytest.approx(1.0, abs=1e-6)
    assert sim_igual == pytest.approx(1.0, abs=1e-6)
    assert coh_ruido is not None and coh_ruido < 0.5
    assert sim_ruido is not None and sim_ruido < 0.9


def test_leer_traza_reutiliza_cache_para_la_misma_ventana(monkeypatch):
    correlacion.limpiar_cache_trazas()
    llamadas = []
    traza = object()

    def falso_sds(stream, desde, hasta):
        llamadas.append((stream, desde, hasta))
        return traza

    monkeypatch.setattr(correlacion, "_leer_sds", falso_sds)
    try:
        assert correlacion.leer_traza("CX.HMBCX..HHZ", 10.0, 20.0) is traza
        assert (
            correlacion.leer_traza("CX.HMBCX..HHZ", 10.0001, 20.0001)
            is traza
        )
        assert len(llamadas) == 1

        # Otra ventana sí requiere una lectura nueva.
        correlacion.leer_traza("CX.HMBCX..HHZ", 30.0, 40.0)
        assert len(llamadas) == 2
    finally:
        correlacion.limpiar_cache_trazas()
