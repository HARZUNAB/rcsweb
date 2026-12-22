"""Pruebas de las rutas de comparación con agencias."""

from __future__ import annotations

from datetime import UTC, datetime
from html import unescape

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import Job, nuevo_uuid
from app.services import agencies
from app.services.workspace import crear_workspace, ruta_workspace


def _job(login) -> Job:
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000001",
                "event_time": "2026-10-01T00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 5.0,
                "magnitude_type": "ML",
                "agency": "eventquery",
                "status": "published",
                "is_published": True,
                "raw_index": 0,
                "source_event_id": "1001",
                "raw": {"Referencia": "Chile", "Percep.": "S"},
            }
        ],
    )
    return job


def _generar(job: Job, monkeypatch) -> None:
    workspace = ruta_workspace(job.id)
    evento = agencies._evento_agencia(
        "EMSC",
        "2026-10-01T00:00:02",
        -30.0,
        -71.0,
        30.0,
        5.1,
        "ML",
        "Chile",
    )
    monkeypatch.setattr(
        agencies,
        "descargar",
        lambda *args, **kwargs: {
            "eventos": {"EMSC": [evento]},
            "errores": {"EMSC": []},
        },
    )
    agencies.generar(
        workspace,
        "eventquery",
        ["EMSC"],
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        4.0,
        referencia_etiqueta="Eventquery",
    )


def test_pagina_sin_comparacion_muestra_formulario(client, login):
    job = _job(login)
    respuesta = client.get(f"/jobs/{job.id}/agencias")
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert "Comparación con agencias" in html
    assert "Comparar agencias" in html
    assert "Todavía no hay una comparación" in html


def test_pagina_muestra_comparacion_y_cobertura(client, login, monkeypatch):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(f"/jobs/{job.id}/agencias")
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert "Eventquery≡EMSC" in html
    assert "Cobertura por agencia" in html
    assert "Pares asociados" in html
    assert 'class="fila-evento-agencias"' in html


def test_urls_de_mapa_usan_un_solo_signo_de_interrogacion(
    client, login, monkeypatch
):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(f"/jobs/{job.id}/agencias")
    html = unescape(respuesta.get_data(as_text=True))
    assert "modal-mapa-agencias" in html
    assert "mapa-general-agencias" in html
    assert "mapa-agencias-regional" in html
    assert "mapa-agencias-detalle" in html
    assert "Ver mapa general" in html
    assert "<details" in html
    assert "mapa.png?vista=comparacion&v=" in html
    assert "mapa/0.png?vista=comparacion&v=" in html
    assert "?vista=comparacion?" not in html
    assert 'target="_blank"' not in html


def test_mapa_fila_acepta_parametro_de_version(client, login, monkeypatch):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(
        f"/jobs/{job.id}/agencias/mapa/0.png"
        "?vista=comparacion&v=2026-12-13%2002%3A50%3A26&alcance=regional"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "image/png"


def test_mapa_fila_acepta_vista_de_detalle(client, login, monkeypatch):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(
        f"/jobs/{job.id}/agencias/mapa/0.png"
        "?vista=comparacion&alcance=detalle"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "image/png"


def test_mapa_fila_rechaza_alcance_invalido(client, login, monkeypatch):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(
        f"/jobs/{job.id}/agencias/mapa/0.png"
        "?vista=comparacion&alcance=otro"
    )
    assert respuesta.status_code == 404


def test_comparar_encola_la_tarea(client, login, monkeypatch):
    job = _job(login)
    llamadas = []

    class Tarea:
        id = "task-123"

    def _delay(*args, **kwargs):
        llamadas.append((args, kwargs))
        return Tarea()

    monkeypatch.setattr(
        "app.blueprints.agencies.comparar_agencias_task.delay", _delay
    )
    respuesta = client.post(
        f"/jobs/{job.id}/agencias/comparar",
        json={
            "referencia": "eventquery",
            "agencias": ["EMSC", "USGS"],
            "minmag": 4.0,
            "desde": "2026-10-01T00:00",
            "hasta": "2026-10-31T23:59",
        },
    )
    assert respuesta.status_code == 200
    datos = respuesta.get_json()
    assert datos == {"estado": "encolado", "task_id": "task-123"}
    assert llamadas
    args, _kwargs = llamadas[0]
    assert args[0] == job.id
    assert args[1] == "eventquery"
    assert args[2] == ["EMSC", "USGS"]


def test_comparar_exige_una_agencia(client, login):
    job = _job(login)
    respuesta = client.post(
        f"/jobs/{job.id}/agencias/comparar",
        json={"referencia": "eventquery", "agencias": [], "minmag": 4.0},
    )
    assert respuesta.status_code == 400
    assert "al menos una agencia" in respuesta.get_json()["mensaje"]


def test_descarga_comparacion(client, login, monkeypatch):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(
        f"/jobs/{job.id}/agencias/descargar/comparacion.csv"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "text/csv"
    assert "EMSC" in respuesta.get_data(as_text=True)


def test_mapa_sin_resultado_da_404(client, login):
    job = _job(login)
    respuesta = client.get(f"/jobs/{job.id}/agencias/mapa.png")
    assert respuesta.status_code == 404


def test_mapa_devuelve_png(client, login, monkeypatch):
    job = _job(login)
    _generar(job, monkeypatch)
    respuesta = client.get(
        f"/jobs/{job.id}/agencias/mapa.png?vista=comparacion"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "image/png"
    assert respuesta.data.startswith(b"\x89PNG")
    respuesta = client.get(
        f"/jobs/{job.id}/agencias/mapa/0.png?vista=comparacion"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "image/png"


def test_pagina_identifica_eventos_con_valores_fuera_de_rango(
    client, login, monkeypatch
):
    job = _job(login)
    workspace = ruta_workspace(job.id)
    evento = agencies._evento_agencia(
        "EMSC",
        "2026-10-01T00:00:04",
        -30.0,
        -71.0,
        30.0,
        5.3,
        "M",
        "Chile",
    )
    evento_dist = agencies._evento_agencia(
        "USGS",
        "2026-10-01T00:00:01",
        -30.4,
        -71.0,
        55.0,
        5.0,
        "ML",
        "Chile",
    )
    monkeypatch.setattr(
        agencies,
        "descargar",
        lambda *args, **kwargs: {
            "eventos": {"EMSC": [evento], "USGS": [evento_dist]},
            "errores": {"EMSC": [], "USGS": []},
        },
    )
    agencies.generar(
        workspace,
        "eventquery",
        ["EMSC", "USGS"],
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        4.0,
        referencia_etiqueta="Eventquery",
    )

    html = client.get(f"/jobs/{job.id}/agencias").get_data(as_text=True)

    assert "Fuera de rango" in html
    assert "Tiempo fuera de rango: EMSC" in html
    assert "Distancia fuera de rango: USGS" in html
    assert "Profundidad fuera de rango: USGS" in html
    assert "Magnitud fuera de rango: EMSC" in html
    assert "Tipo de magnitud distinto: EMSC" in html
    assert ">tiempo</span>" in html
    assert ">dist</span>" in html
    assert ">prof</span>" in html
    assert ">mag</span>" in html
    assert ">tipo</span>" in html


def test_fila_vista_calcula_flags_en_resultados_anteriores():
    from app.blueprints import agencies as agencies_blueprint

    fila = {
        "tipo_mag": "MLv",
        "agencias": [
            {
                "agencia": "GFZ",
                "dt_seg": 2.0,
                "dist_km": 45.0,
                "dprof": 25.0,
                "dmag": 0.1,
                "tipo_mag": "mb",
            }
        ],
    }
    vista = agencies_blueprint._fila_vista(fila)
    detalle = vista["agencias_detalle"][0]
    assert detalle["flag_tiempo"] is False
    assert detalle["flag_dist"] is True
    assert detalle["flag_prof"] is True
    assert detalle["flag_mag"] is False
    assert detalle["flag_tipo_mag"] is True
    assert vista["tiene_fuera_rango"] is True
    assert vista["agencias_fuera_dist"] == ["GFZ"]
    assert vista["agencias_fuera_prof"] == ["GFZ"]
    assert vista["agencias_fuera_tipo_mag"] == ["GFZ"]


def test_extent_eventos_mapa_ajusta_a_los_eventos():
    from app.services import plots

    extent = plots.extent_eventos_mapa(
        [
            {
                "longitud": -74.0,
                "latitud": -39.0,
                "agencias": [{"longitud": -70.0, "latitud": -18.0}],
            }
        ],
        margen=0.5,
        aspecto_minimo=0.8,
    )
    lon_min, lon_max, lat_min, lat_max = extent
    assert lat_min == -39.5
    assert lat_max == -17.5
    assert abs((lon_max - lon_min) / (lat_max - lat_min) - 0.8) < 1e-6
    assert lon_max < -50
