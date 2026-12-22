"""Pruebas de la comparación con agencias externas."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.services import agencies as a


def _dt(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def _ref(
    fecha: str,
    lat: float,
    lon: float,
    *,
    prof: float = 30.0,
    mag: float = 5.0,
    evento: str = "eventquery:000001",
) -> dict:
    instante = _dt(fecha)
    return {
        "_dt": instante,
        "_lat": lat,
        "_lon": lon,
        "evento": evento,
        "id_evento_fuente": "123",
        "fila_catalogo": 1,
        "fecha_hora": instante.strftime("%Y-%m-%d %H:%M:%S"),
        "latitud": lat,
        "longitud": lon,
        "profundidad_km": prof,
        "magnitud": mag,
        "tipo_mag": "ML",
        "percibido": "S",
        "referencia": "Chile",
        "agencias": [],
    }


def _ag(
    fecha: str,
    lat: float,
    lon: float,
    *,
    prof: float = 30.0,
    mag: float = 5.0,
    agencia: str = "EMSC",
    referencia: str = "Region",
) -> dict:
    instante = _dt(fecha)
    return {
        "_dt": instante,
        "agencia": agencia,
        "fecha_hora": instante.strftime("%Y-%m-%d %H:%M:%S"),
        "latitud": lat,
        "longitud": lon,
        "prof": prof,
        "magnitud": mag,
        "tipo_mag": "M",
        "referencia": referencia,
    }


def _comparar(referencias, agencias_eventos, **kwargs):
    return a.comparar(
        referencias,
        agencias_eventos,
        referencia="eventquery",
        referencia_etiqueta="Eventquery",
        inicio=_dt("2026-01-01T00:00:00"),
        fin=_dt("2026-01-01T23:59:59"),
        minmag=0.0,
        **kwargs,
    )


def test_asocia_en_el_limite_de_tiempo():
    referencia = _ref("2026-01-01 00:00:00", -33.0, -71.0)
    evento = _ag("2026-01-01 00:00:06", -33.0, -71.0)
    resultado = _comparar([referencia], {"EMSC": [evento]})
    assert resultado["resumen"]["con_contraparte"] == 1
    assert resultado["comparacion"][0]["agencias"][0]["dt_seg"] == 6.0


def test_no_asocia_fuera_del_limite_de_tiempo():
    referencia = _ref("2026-01-01 00:00:00", -33.0, -71.0)
    evento = _ag("2026-01-01 00:00:07", -33.0, -71.0)
    resultado = _comparar([referencia], {"EMSC": [evento]})
    assert resultado["resumen"]["con_contraparte"] == 0
    assert resultado["resumen"]["sin_contraparte"] == 1


def test_usa_distancia_en_km_y_no_caja_de_grados():
    referencia = _ref("2026-01-01 00:00:00", 0.0, 0.0)
    dentro = _ag("2026-01-01 00:00:00", 0.0, 0.67)
    fuera = _ag("2026-01-01 00:00:00", 0.0, 0.68)
    assert a.distancia_km(0, 0, 0, 0.67) < a.TOL_KM
    assert a.distancia_km(0, 0, 0, 0.68) > a.TOL_KM
    resultado = _comparar([referencia], {"EMSC": [dentro]})
    assert resultado["resumen"]["con_contraparte"] == 1
    resultado = _comparar([referencia], {"EMSC": [fuera]})
    assert resultado["resumen"]["con_contraparte"] == 0


def test_asocia_en_alta_latitud():
    referencia = _ref("2026-01-01 00:00:00", -80.0, -70.0)
    evento = _ag("2026-01-01 00:00:00", -80.0, -72.0)
    assert a.distancia_km(-80, -70, -80, -72) < a.TOL_KM
    resultado = _comparar([referencia], {"EMSC": [evento]})
    assert resultado["resumen"]["con_contraparte"] == 1


def test_asocia_cruzando_la_medianoche():
    referencia = _ref("2026-01-02 00:00:02", -33.0, -71.0)
    evento = _ag("2026-01-01 23:59:58", -33.0, -71.0)
    resultado = _comparar([referencia], {"EMSC": [evento]})
    assert resultado["resumen"]["con_contraparte"] == 1


def test_marca_tiempo_y_magnitud_fuera_de_rango():
    referencia = _ref("2026-01-01 00:00:00", -33.0, -71.0, mag=5.0)
    evento = _ag("2026-01-01 00:00:04", -33.0, -71.0, mag=5.3)
    resultado = _comparar([referencia], {"EMSC": [evento]})
    detalle = resultado["comparacion"][0]["agencias"][0]
    assert detalle["flag_tiempo"] is True
    assert detalle["flag_dist"] is False
    assert detalle["flag_prof"] is False
    assert detalle["flag_mag"] is True
    assert detalle["flag_tipo_mag"] is True
    assert detalle["flags"] == "time-mag-type-"


def test_marca_distancia_profundidad_y_tipo_de_magnitud():
    referencia = _ref(
        "2026-01-01 00:00:00",
        -33.0,
        -71.0,
        prof=30.0,
        mag=5.0,
    )
    evento = _ag(
        "2026-01-01 00:00:00",
        -33.4,
        -71.0,
        prof=55.0,
        mag=5.0,
    )
    resultado = _comparar([referencia], {"EMSC": [evento]})
    detalle = resultado["comparacion"][0]["agencias"][0]
    assert detalle["flag_tiempo"] is False
    assert detalle["flag_dist"] is True
    assert detalle["flag_prof"] is True
    assert detalle["flag_mag"] is False
    assert detalle["flag_tipo_mag"] is True
    assert detalle["flags"] == "dist-prof-type-"


def test_agrupa_en_cadena_agencias_distintas():
    eventos = [
        _ag("2026-01-01 00:00:00", -33.0, -71.0, agencia="EMSC"),
        _ag("2026-01-01 00:00:04", -33.0, -71.0, agencia="USGS"),
        _ag("2026-01-01 00:00:08", -33.0, -71.0, agencia="GFZ"),
    ]
    grupos = a._asociar_entre_agencias(eventos)
    assert [len(grupo) for grupo in grupos] == [3]


def test_no_mezcla_dos_eventos_de_la_misma_agencia():
    eventos = [
        _ag("2026-01-01 00:00:00", -33.0, -71.0, agencia="EMSC"),
        _ag("2026-01-01 00:00:01", -33.0, -71.0, agencia="EMSC"),
    ]
    grupos = a._asociar_entre_agencias(eventos)
    assert [len(grupo) for grupo in grupos] == [1, 1]


def test_texto_agencias_marca_superposiciones():
    soluciones = [
        {"agencia": "Eventquery", "latitud": -32.99, "longitud": -70.99},
        {"agencia": "EMSC", "latitud": -33.0001, "longitud": -71.0001},
        {"agencia": "USGS", "latitud": -33.0001, "longitud": -71.0001},
    ]
    assert a._texto_agencias(soluciones, "Eventquery") == (
        "Eventquery + EMSC≡USGS"
    )


def test_comparacion_calcula_distancia_maxima():
    referencia = _ref("2026-01-01 00:00:00", -33.0, -71.0)
    eventos = [
        _ag("2026-01-01 00:00:01", -33.0, -71.0, agencia="EMSC"),
        _ag("2026-01-01 00:00:02", -33.1, -71.0, agencia="USGS"),
    ]
    resultado = _comparar([referencia], {"EMSC": [eventos[0]], "USGS": [eventos[1]]})
    fila = resultado["comparacion"][0]
    assert fila["n_agencias"] == 2
    assert fila["dist_max_km"] == pytest.approx(11.1, abs=0.1)


def test_csv_gfz_tolera_cabecera_con_almohadilla():
    texto = (
        "#EventID|Time|Latitude|Longitude|Depth|Author|Catalog|Contributor|"
        "ContributorID|MagType|Magnitude|MagAuthor|RegionName|LastUpdate\n"
        "gfz2026abcd|2026-01-01 00:00:00|-33.0|-71.0|30|GFZ|GFZ|GFZ|1|"
        "M|5.2|GFZ|Chile|2026-01-01 00:00:00\n"
    )
    eventos = a._csv_gfz(texto)
    assert len(eventos) == 1
    assert eventos[0]["agencia"] == "GFZ"
    assert eventos[0]["latitud"] == -33.0
    assert eventos[0]["magnitud"] == 5.2


def test_instante_acepta_epoch_en_milisegundos():
    valor = a._instante(1767225600000)
    assert valor is not None
    assert valor.year == 2026
    assert valor.tzinfo is not None


def test_generar_escribe_artefactos(tmp_path, monkeypatch):
    referencia = _ref("2026-01-01 00:00:00", -33.0, -71.0)
    evento = _ag("2026-01-01 00:00:02", -33.01, -71.01)
    monkeypatch.setattr(
        a, "eventos_referencia", lambda *args, **kwargs: [referencia]
    )
    monkeypatch.setattr(
        a,
        "descargar",
        lambda *args, **kwargs: {
            "eventos": {"EMSC": [evento]},
            "errores": {"EMSC": []},
        },
    )
    resultado = a.generar(
        tmp_path,
        "eventquery",
        ["EMSC"],
        _dt("2026-01-01T00:00:00"),
        _dt("2026-01-01T23:59:59"),
        4.0,
        referencia_etiqueta="Eventquery",
    )
    salida = a.ruta_salida(tmp_path)
    assert resultado["resumen"]["con_contraparte"] == 1
    assert (salida / "comparacion_agencias.json").is_file()
    assert (salida / "comparacion_agencias.csv").is_file()
    assert (salida / "comparacion_agencias_larga.csv").is_file()
    assert (salida / "agencias_sin_contraparte.csv").is_file()
    assert (salida / "cobertura_agencias.csv").is_file()
    assert (salida / "resumen.json").is_file()
    estado = a.leer_estado(tmp_path)
    assert estado["estado"] == "ok"
    guardado = json.loads(
        (salida / "comparacion_agencias.json").read_text(encoding="utf-8")
    )
    assert guardado["comparacion"][0]["agencias_texto"] == (
        "Eventquery + EMSC"
    )


def test_eventos_mapa_arma_referencia_y_agencias():
    referencia = _ref("2026-01-01 00:00:00", -33.0, -71.0)
    evento = _ag("2026-01-01 00:00:02", -33.0, -71.0)
    resultado = _comparar([referencia], {"EMSC": [evento]})
    eventos = a.eventos_mapa(
        {
            "comparacion": resultado["comparacion"],
            "sin_contraparte": resultado["sin_contraparte"],
        },
        "comparacion",
        0,
    )
    assert len(eventos) == 1
    assert eventos[0]["rol"] == "referencia"
    assert eventos[0]["agencias"][0]["agencia"] == "EMSC"


def test_cobertura_calcula_rezago():
    fin = _dt("2026-01-02T00:00:00")
    evento = _ag("2026-01-01 00:00:00", -33.0, -71.0)
    cobertura = a._cobertura({"EMSC": [evento]}, fin - timedelta(days=1), fin, 4.0, {})
    assert cobertura["agencias"][0]["agencia"] == "EMSC"
    assert cobertura["agencias"][0]["rezago"] == "1.0 d"
