"""Pruebas de los paneles por perfil y de la agrupación por territorios."""

from __future__ import annotations

import csv
import gzip
import json
import re
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import (
    Job,
    ReviewRequest,
    ReviewRequestEvent,
    User,
    nuevo_uuid,
    utcnow,
)
from app.services import indicios, minas, panels, picks_coverage, plots, review_drafts
from app.services.workspace import crear_workspace, ruta_workspace


def _decodificar_datos_panel(payload):
    campos = payload.get("campos_evento") or []
    defectos = payload.get("defectos_evento") or {}
    eventos = []
    for fila in payload.get("eventos") or []:
        evento = {}
        for campo in campos:
            valor = defectos.get(campo)
            if isinstance(valor, dict):
                valor = dict(valor)
            elif isinstance(valor, list):
                valor = list(valor)
            evento[campo] = valor
        if isinstance(fila, list):
            for indice in range(0, len(fila), 2):
                evento[campos[fila[indice]]] = fila[indice + 1]
        elif isinstance(fila, dict):
            evento.update(fila)
        eventos.append(evento)
    datos = dict(payload)
    datos["eventos"] = eventos
    return datos


def _datos_panel(client, job_id, query_string=None):
    respuesta = client.get(
        f"/jobs/{job_id}/paneles/datos",
        query_string=query_string or {},
        headers={"Accept-Encoding": "identity"},
    )
    assert respuesta.status_code == 200
    return _decodificar_datos_panel(
        json.loads(respuesta.get_data(as_text=True))
    )


class _BandejaFakeRedis:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None):
        self.datos[clave] = valor

    def delete(self, clave):
        self.datos.pop(clave, None)

    def expire(self, clave, ttl):
        return clave in self.datos

    def ttl(self, clave):
        return 43200

    def scan_iter(self, match=None, count=None):
        import fnmatch

        for clave in list(self.datos):
            if match is None or fnmatch.fnmatch(clave, match):
                yield clave


def _job() -> Job:
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    crear_workspace(job.id)
    return job


def _perfil_sintetico() -> dict:
    return {
        "id": "P001",
        "lat_media": -30.0,
        "slab": {
            "p": [0, 100, 200],
            "depth": [10, 20, 30],
            "lat": [-30, -30.5, -31],
            "lon": [-71, -71.5, -72],
        },
        "topo_p": [0, 100, 200],
        "topo_alt": [0, 1000, 0],
    }


def _asignacion_falsa(monkeypatch):
    def _asignar(eventos):
        for evento in eventos:
            if evento["lat"] > -35:
                evento["perfil"] = "P001"
                evento["along_km"] = 50.0
                evento["residuo_km"] = 12.3
                evento["perp_km"] = 4.5
                evento["sospechoso"] = False
            else:
                evento["perfil"] = None
                evento["residuo_km"] = None
                evento["perp_km"] = None
                evento["sospechoso"] = True
        return eventos, [_perfil_sintetico()]

    monkeypatch.setattr(panels, "_asignar", _asignar)
    monkeypatch.setattr(plots, "_perfiles", lambda: [_perfil_sintetico()])


def test_panel_catalogo_agrupa_por_perfil_y_territorio(app, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "seiscomp_parametros.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,ana\n"
        "1,2026-10-02 00:00:00,-40.0,-100.0,20.0,3.5,ML,beto\n",
        encoding="utf-8",
    )
    (workspace / "resultados").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "seiscomp": {
                        "archivo": "datos/seiscomp_parametros.csv",
                        "filas": 2,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    datos = panels.cargar(workspace, "catalogo_seiscomp")

    assert datos["total"] == 2
    assert datos["con_perfil"] == 1
    assert datos["sin_perfil"] == 1
    assert datos["perfiles"][0]["id"] == "P001"
    assert datos["territorios"][0]["nombre"] == "Otros"
    assert datos["muestra_percibidos"] is False
    con_perfil = next(
        evento for evento in datos["eventos"] if evento["perfil"] == "P001"
    )
    assert con_perfil["residuo_km"] == 12.3
    assert con_perfil["perp_km"] == 4.5


def test_panel_eventquery_cuenta_percibidos(app, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,Santiago,S\n"
        "1,2026-10-02 00:00:00,-30.1,-71.1,20.0,3.5,ML,Valparaiso,N\n",
        encoding="utf-8",
    )
    (workspace / "resultados").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "eventquery": {
                        "archivo": "datos/new_2_eventquery.csv",
                        "filas": 2,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    datos = panels.cargar(workspace, "catalogo_eventquery")

    assert datos["total"] == 2
    assert datos["muestra_percibidos"] is True
    assert datos["percibidos"] == 1
    perfil = datos["perfiles"][0]
    assert perfil["percibidos"] == 1
    assert perfil["tiene_percibidos"] is True



def test_panel_observaciones_deduplica_repetidos(app, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)

    (resultados / "no_publicados_seisan.csv").write_text(
        "Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,ana\n",
        encoding="utf-8",
    )
    (resultados / "no_actualizados_seiscomp.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,"
        "tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-02 00:00:00,-31.0,-71.5,20.0,4.0,ML,Alta,Esta fuente\n",
        encoding="utf-8",
    )
    filas_repetidas = (
        "fecha_hora,latitud,longitud,prof,mag,tipomag,analista\n"
        "2026-10-03 00:00:00,-32.0,-72.0,15.0,3.2,ML,ana\n"
        "2026-10-03 00:00:01,-32.001,-72.001,15.0,3.1,ML,beto\n"
    )
    (resultados / "repetidos_seisan_amplio.csv").write_text(
        filas_repetidas, encoding="utf-8"
    )
    (resultados / "repetidos_seisan_estricto.csv").write_text(
        filas_repetidas, encoding="utf-8"
    )

    datos = panels.cargar(workspace, "observaciones")

    assert datos["total"] == 3  # 1 no actualizado + 2 repetidos; no_publicados se ignora
    tipos = [evento["tipo_observacion"] for evento in datos["eventos"]]
    assert tipos.count("no_publicado") == 0
    assert tipos.count("no_actualizado") == 1
    assert tipos.count("repetido") == 2
    repetido = next(e for e in datos["eventos"] if e["tipo_observacion"] == "repetido")
    assert set(repetido["informes"]) == {"seisan_amplio", "seisan_estricto"}


def test_ruta_paneles_renderiza_el_resumen(client, login, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )
    login()

    respuesta = client.get(f"/jobs/{job.id}/paneles?dataset=observaciones")

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Contexto sismotectónico" in html
    assert "P001" in html
    assert "panel-mapa" in html
    assert 'id="panel-mapa-vacio"' in html
    assert "Sin eventos para mostrar" in html
    assert "panel-perfil-col" in html
    assert 'id="panel-grupos"' in html
    assert "panel-grupos-scroll" in html
    assert 'id="panel-perfil-vacio"' in html
    assert "Perfil no disponible" in html
    assert "vineta.js" in html
    assert 'id="panel-historico"' in html
    assert 'id="panel-historico-estado"' in html
    assert 'data-url-historico=' in html
    assert "Sismo no percibido / registrado" in html
    assert "Soluciones superpuestas" in html
    assert 'id="panel-seleccionar-todos"' in html
    assert 'id="panel-descargar-todo"' in html
    assert 'id="panel-descargar-filtrado"' in html
    assert 'id="panel-descargar-seleccionados"' in html
    assert 'id="panel-seleccionados-count"' in html
    assert 'data-dataset="observaciones"' in html
    assert "senal_progreso.js" in html
    assert 'id="panel-evento-detalle"' in html
    assert 'id="panel-evento-contenido"' in html
    assert 'id="panel-cerrar-evento"' in html
    assert 'data-job-id=' in html
    assert 'data-url-datos=' in html
    assert 'id="panel-datos"' not in html
    assert '"slab_lon"' in html
    assert "Solución preferente" in html
    assert "Solución no preferente" in html
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    assert datos["titulo"] == "Resultados"
    assert datos["eventos"][0]["lat"] == -30.0
    assert datos["eventos"][0]["tipo_observacion"] == "no_actualizado"
    assert (
        "/resultados/no_actualizados/seisan/0/revisar"
        in datos["eventos"][0]["revision_url"]
    )


def test_paneles_carga_datos_compactos_aparte_y_con_gzip(
    client, login, monkeypatch
):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    (workspace / "resultados").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados" / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    assert 'id="panel-datos"' not in html
    assert 'data-url-datos="' in html
    assert 'data-url-grafico="' in html

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/datos",
        query_string={"dataset": "observaciones"},
        headers={"Accept-Encoding": "gzip"},
    )
    assert respuesta.status_code == 200
    assert respuesta.headers["Content-Encoding"] == "gzip"
    payload = json.loads(
        gzip.decompress(respuesta.get_data()).decode("utf-8")
    )
    assert "campos_evento" in payload
    assert "defectos_evento" in payload
    assert isinstance(payload["eventos"][0], list)
    assert len(payload["eventos"][0]) < len(payload["campos_evento"]) * 2
    evento = _decodificar_datos_panel(payload)["eventos"][0]
    assert evento["fuente"] in ("seisan", "seiscomp")
    assert evento["tipo_observacion"] == "no_actualizado"

    grafico = client.get(
        f"/jobs/{job.id}/paneles/perfil/P001/grafico",
        headers={"Accept-Encoding": "identity"},
    )
    assert grafico.status_code == 200
    series = grafico.get_json()["P001"]
    assert series["slab_lon"] == [-71.0, -71.5, -72.0]
    assert client.get(
        f"/jobs/{job.id}/paneles/perfil/P999/grafico"
    ).status_code == 404


def test_filtrar_recalcula_resumenes():
    eventos = [
        {
            "perfil": "P001",
            "territorio": None,
            "lat": -30.0,
            "lon": -71.0,
            "along_km": 50.0,
            "tipo_observacion": "no_actualizado",
            "fuente": "seisan",
            "sospechoso": True,
            "revision": "",
        },
        {
            "perfil": "P001",
            "territorio": None,
            "lat": -31.0,
            "lon": -71.5,
            "along_km": 60.0,
            "tipo_observacion": "repetido",
            "fuente": "seiscomp",
            "sospechoso": False,
            "revision": "Alta",
        },
        {
            "perfil": None,
            "territorio": "Nacional",
            "lat": -40.0,
            "lon": -100.0,
            "along_km": None,
            "tipo_observacion": "no_actualizado",
            "fuente": "seiscomp",
            "sospechoso": False,
            "revision": "",
        },
    ]
    datos = {"eventos": eventos, "total": 3, "perfiles": [], "territorios": []}

    filtrado = panels.filtrar(datos, "no_actualizado", "seiscomp")

    assert filtrado["total"] == 1
    assert filtrado["con_perfil"] == 0
    assert filtrado["sin_perfil"] == 1
    assert filtrado["perfiles"] == []
    assert filtrado["territorios"][0]["nombre"] == "Nacional"
    assert filtrado["territorios"][0]["no_actualizados"] == 1
    assert len(filtrado["eventos"]) == 1
    assert filtrado["eventos"][0]["fuente"] == "seiscomp"


def test_conteos_por_tipo_y_fuente():
    eventos = [
        {"tipo_observacion": "no_actualizado", "fuente": "seisan"},
        {"tipo_observacion": "no_actualizado", "fuente": "seiscomp"},
        {"tipo_observacion": "repetido", "fuente": "seiscomp"},
    ]

    conteos = panels.conteos({"eventos": eventos})

    assert conteos["tipos"] == {
        "no_actualizado": 2,
        "repetido": 1,
    }
    assert conteos["fuentes_por_tipo"]["no_actualizado"] == {
        "seisan": 1,
        "seiscomp": 1,
    }
    assert conteos["fuentes_todos"] == {"seisan": 1, "seiscomp": 2}


def test_ruta_paneles_filtra_por_tipo_y_fuente(client, login, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )
    (resultados / "no_actualizados_seiscomp.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-02 00:00:00,-31.0,-71.5,20.0,3.5,ML,,,beto\n",
        encoding="utf-8",
    )
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={
            "dataset": "observaciones",
            "tipo": "no_actualizado",
            "fuente": "seiscomp",
        },
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'data-scroll="1"' in html
    assert "Ir al listado" in html
    assert "Volver a los paneles" in html
    assert "Fuente" in html
    assert "Tipo" in html
    assert "Filtro:" in html
    assert "data-url-regiones=" in html
    assert 'id="panel-centrar-mapa"' in html
    # Eventquery es la referencia y no aparece como fuente de Observaciones.
    assert "fuente=eventquery" not in html
    assert '<span class="btn btn-sm btn-outline-secondary disabled"' not in html
    assert 'id="panel-perfil-detalle"' in html
    assert "SeisComp" in html
    assert "Seisan" in html
    datos = _datos_panel(
        client,
        job.id,
        {
            "dataset": "observaciones",
            "tipo": "no_actualizado",
            "fuente": "seiscomp",
        },
    )
    assert datos["total"] == 1
    assert datos["eventos"][0]["fuente"] == "seiscomp"
    assert datos["eventos"][0]["tipo_observacion"] == "no_actualizado"


def test_ruta_paneles_cuenta_tipos_para_la_fuente(client, login, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )
    (resultados / "no_actualizados_seiscomp.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-02 00:00:00,-31.0,-71.5,20.0,3.5,ML,,,beto\n",
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones", "fuente": "seisan"},
    ).get_data(as_text=True)

    assert "Filtro:" in html
    assert "Todos los tipos" in html
    assert "Seisan" in html
    assert "(1 evento)" in html
    assert "fuente=eventquery" not in html
    assert '<span class="btn btn-sm btn-outline-secondary disabled"' not in html


def test_territorio_evento_usa_clasificacion_precisa(monkeypatch):
    clasificaciones = {
        (-33.0, -71.0): {"pais": "Chile"},
        (-16.0, -71.0): {"pais": "Chile"},
        (-27.0, -109.0): {"pais": "Chile"},
        (-33.6, -78.8): {"pais": "Chile"},
        (-42.5, -74.0): {"pais": "Chile"},
        (7.0, -80.0): {"pais": "Panamá"},
        (-60.0, -60.0): {"pais": ""},
        (-0.8, -20.7): {"pais": ""},
        (-40.0, -100.0): {"pais": ""},
    }
    monkeypatch.setattr(
        panels.ubicacion,
        "clasificar",
        lambda lat, lon: clasificaciones.get((lat, lon)),
    )

    assert panels._territorio_evento(-33.0, -71.0) == "Nacional"
    assert panels._territorio_evento(-16.0, -71.0) == "Nacional"
    assert panels._territorio_evento(-27.0, -109.0) == "Insular"
    assert panels._territorio_evento(-33.6, -78.8) == "Insular"
    assert panels._territorio_evento(-42.5, -74.0) == "Nacional"
    assert panels._territorio_evento(7.0, -80.0) == "Otros"
    assert panels._territorio_evento(-60.0, -60.0) == "Antártico"
    assert panels._territorio_evento(-0.8, -20.7) == "Otros"
    assert panels._territorio_evento(-40.0, -100.0) == "Otros"


def test_territorio_evento_respaldo_sin_geometrias(monkeypatch):
    monkeypatch.setattr(panels.ubicacion, "clasificar", lambda lat, lon: None)

    assert panels._territorio_evento(-33.0, -71.0) == "Nacional"
    assert panels._territorio_evento(-33.6, -78.8) == "Insular"
    assert panels._territorio_evento(-60.0, -60.0) == "Antártico"
    assert panels._territorio_evento(7.0, -80.0) == "Otros"


def test_panel_evento_de_otro_pais_va_a_otros(app, monkeypatch):
    _asignacion_falsa(monkeypatch)
    monkeypatch.setattr(
        panels.ubicacion,
        "clasificar",
        lambda lat, lon: {"pais": "Perú"} if (lat, lon) == (-40.0, -100.0) else None,
    )
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-40.0,-100.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )

    datos = panels.cargar(workspace, "observaciones")

    assert [t["nombre"] for t in datos["territorios"]] == ["Otros"]
    assert datos["eventos"][0]["territorio"] == "Otros"


def test_panel_catalogo_eventquery_incluye_analista_probable(app, monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    datos_dir = workspace / "datos"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-10-03 15:53:56,-30.0,-71.0,30.0,2.8,ML,Coquimbo,S\n",
        encoding="utf-8",
    )
    (datos_dir / "atribucion_seisan.csv").write_text(
        "fecha_eventquery,lat_eventquery,lon_eventquery,analista,dt_seg,fuente\n"
        "2026-10-03 15:53:56,-30.0,-71.0,beto,0.0,seisan\n",
        encoding="utf-8",
    )
    (datos_dir / "atribucion_seiscomp.csv").write_text(
        "fecha_eventquery,lat_eventquery,lon_eventquery,analista,dt_seg,fuente\n"
        "2026-10-03 15:53:56,-30.0,-71.0,cris,0.0,seiscomp\n",
        encoding="utf-8",
    )
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "eventquery": {
                        "archivo": "datos/new_2_eventquery.csv",
                        "filas": 1,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    datos = panels.cargar(workspace, "catalogo_eventquery")

    assert datos["eventos"][0]["analista"] == "SeisComp: cris; Seisan: beto"


def _preparar_referencia_con_senal(job):
    workspace = ruta_workspace(job.id)
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    fecha = "2026-10-03 15:53:56"
    (datos / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        f"0,{fecha},-30.0,-71.0,30.0,2.8,ML,Coquimbo,S\n",
        encoding="utf-8",
    )
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "eventquery": {
                        "archivo": "datos/new_2_eventquery.csv",
                        "filas": 1,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    fuentes = ("seiscomp", "seisan")
    for fuente in fuentes:
        evento_id = f"{fuente}:000001"
        canonical.escribir_registros(
            canonical.ruta_canonica(workspace, fuente),
            [
                {
                    "source_id": fuente,
                    "event_id": evento_id,
                    "source_event_id": "1",
                    "event_time": fecha,
                    "latitude": -30.0,
                    "longitude": -71.0,
                    "depth_km": 30.0,
                    "magnitude": 2.8,
                    "magnitude_type": "ML",
                    "analyst": "ana",
                    "raw_index": 0,
                    "raw": {},
                }
            ],
        )
        atribucion = datos / f"atribucion_{fuente}.csv"
        with atribucion.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(
                archivo,
                fieldnames=[
                    "n_fila_eventquery",
                    "fecha_eventquery",
                    "lat_eventquery",
                    "lon_eventquery",
                    "fecha_local",
                    "lat_local",
                    "lon_local",
                    "prof_local",
                    "mag_local",
                    "tipo_mag_local",
                    "analista",
                    "dt_seg",
                    "dist_km",
                    "fuente",
                ],
            )
            escritor.writeheader()
            escritor.writerow(
                {
                    "n_fila_eventquery": "0",
                    "fecha_eventquery": fecha,
                    "lat_eventquery": "-30.0",
                    "lon_eventquery": "-71.0",
                    "fecha_local": fecha,
                    "lat_local": "-30.0",
                    "lon_local": "-71.0",
                    "prof_local": "30.0",
                    "mag_local": "2.8",
                    "tipo_mag_local": "ML",
                    "analista": "ana",
                    "dt_seg": "0.0",
                    "dist_km": "0.1",
                    "fuente": fuente,
                }
            )
        ruta_picks = picks_coverage.ruta(workspace, fuente)
        with ruta_picks.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=picks_coverage.CAMPOS)
            escritor.writeheader()
            escritor.writerow(
                {
                    "fuente": fuente,
                    "evento": evento_id,
                    "id_evento_fuente": "1",
                    "fecha_hora": fecha,
                    "latitud": -30.0,
                    "longitud": -71.0,
                    "profundidad_km": 30.0,
                    "magnitud": 2.8,
                    "analista": "ana",
                    "fila_catalogo": "0",
                    "n_usadas": "5",
                    "sin_picar_n": "10",
                    "no_usadas_n": "0",
                    "fases_no_usadas_n": "0",
                    "total_n": "10",
                    "min_distancia_km": "54.2",
                    "prioridad": "Alta",
                    "estaciones": "C1.V18A 54.2 km sin picar",
                    "detalle": "[]",
                    "fases_no_usadas": "[]",
                    "senal_n": "2" if fuente == "seiscomp" else "0",
                    "senal_estaciones": (
                        "C1.V18A (1-10,2-15)"
                        if fuente == "seiscomp"
                        else ""
                    ),
                    "senal_estado": (
                        "analizado" if fuente == "seiscomp" else "pendiente"
                    ),
                    "senal_actualizado": "",
                    "actualizado": "",
                }
            )
        fila = {campo: "" for campo in indicios.CAMPOS_EVENTO}
        fila.update(
            {
                "fuente": fuente,
                "evento": evento_id,
                "fecha_hora": fecha,
                "fila_catalogo": "0",
                "cruce_eventquery": "con_cruce",
                "fuerza": "fuerte",
                "prioridad": "Alta",
                "patron": "puntual",
                "contexto": "fuerte",
                "n_disponibles": "12",
                "n_usadas": "5",
                "max_residual_usado": "0.8",
                "wadati_calidad": "consistente",
                "sospechoso": "No",
            }
        )
        ruta_calidad = indicios.ruta_calidad(workspace, fuente)
        ruta_calidad.parent.mkdir(parents=True, exist_ok=True)
        with ruta_calidad.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(
                archivo, fieldnames=indicios.CAMPOS_EVENTO
            )
            escritor.writeheader()
            escritor.writerow(fila)


def test_panel_eventquery_destaca_solucion_preferente(
    client, login, monkeypatch
):
    monkeypatch.setattr(
        "app.blueprints.panels.availability.configurada", lambda: True
    )
    job = _panel_con_perfil_y_territorio(monkeypatch)
    _preparar_referencia_con_senal(job)
    workspace = ruta_workspace(job.id)
    for fuente, analista, dt, dist in (
        ("seiscomp", "eatl", "0.0", "0.5"),
        ("seisan", "Jere", "2.0", "15.8"),
    ):
        ruta = workspace / "datos" / f"atribucion_{fuente}.csv"
        with ruta.open(encoding="utf-8", newline="") as archivo:
            lector = csv.DictReader(archivo)
            campos = lector.fieldnames or []
            filas = list(lector)
        for fila in filas:
            fila.update(
                {"analista": analista, "dt_seg": dt, "dist_km": dist}
            )
        with ruta.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=campos)
            escritor.writeheader()
            escritor.writerows(filas)
    login()

    datos = _datos_panel(
        client, job.id, {"dataset": "catalogo_eventquery"}
    )
    evento = datos["eventos"][0]
    atribucion = evento["atribucion_publicacion"]
    assert atribucion["multiple"] is True
    assert atribucion["preferente"]["analista"] == "eatl"
    assert [otro["analista"] for otro in atribucion["otros"]] == ["Jere"]
    por_fuente = {
        solucion["fuente"]: solucion
        for solucion in evento["soluciones_senal"]
    }
    assert por_fuente["seiscomp"]["es_preferente"] is True
    assert por_fuente["seisan"]["es_preferente"] is False

    grupo = client.get(
        f"/jobs/{job.id}/paneles/catalogo_eventquery/perfil/P001"
    ).get_data(as_text=True)
    assert "Preferente" in grupo
    assert "eatl" in grupo
    assert "Jere" in grupo


def test_eventquery_muestra_senales_de_sus_soluciones_locales(
    client, login, monkeypatch
):
    monkeypatch.setattr(
        "app.blueprints.panels.availability.configurada", lambda: True
    )
    job = _panel_con_perfil_y_territorio(monkeypatch)
    _preparar_referencia_con_senal(job)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "catalogo_eventquery"},
    ).get_data(as_text=True)
    datos = _datos_panel(client, job.id, {"dataset": "catalogo_eventquery"})
    evento = datos["eventos"][0]
    assert len(evento["soluciones_senal"]) == 2
    por_fuente = {
        solucion["fuente"]: solucion
        for solucion in evento["soluciones_senal"]
    }
    assert por_fuente["seiscomp"]["picks_senal_n"] == 2
    assert por_fuente["seiscomp"]["picks_senal_estado"] == "analizado"
    assert por_fuente["seiscomp"]["senal_evento_id"] == "seiscomp:000001"
    assert por_fuente["seisan"]["picks_senal_estado"] == "pendiente"
    assert por_fuente["seisan"]["senal_fuente"] == "seisan"
    assert "Las señales corresponden a la solución local" in html

    grupo = client.get(
        f"/jobs/{job.id}/paneles/catalogo_eventquery/perfil/P001"
    ).get_data(as_text=True)
    assert "Solución local cruzada" in grupo
    assert "seiscomp:000001" in grupo
    assert "seisan:000001" in grupo
    assert "2 P+S" in grupo
    assert "señal pendiente" in grupo
    assert 'data-senal-evento="seisan:000001"' in grupo
    assert 'data-senal-fuente="seisan"' in grupo
    assert "celda-sin-aportar" in grupo
    assert "js-soluciones-detalle" in grupo
    assert "data-soluciones=" in grupo
    assert "js/soluciones_panel.js" in grupo


def test_paneles_avisa_si_falta_calidad(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)

    assert "calidad completa de este trabajo no está generada" in html
    assert "generar-calidad" in html
    assert "seisan" in html


def test_indice_paneles_referencia_no_muestra_cruce(
    client, login, monkeypatch
):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    datos_dir = workspace / "datos"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-10-03 15:53:56,-30.0,-71.0,30.0,2.8,ML,Coquimbo,S\n",
        encoding="utf-8",
    )
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "eventquery": {
                        "archivo": "datos/new_2_eventquery.csv",
                        "filas": 1,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "catalogo_eventquery"},
    ).get_data(as_text=True)
    datos = _datos_panel(client, job.id, {"dataset": "catalogo_eventquery"})

    assert datos["mostrar_cruce"] is False
    assert "<th>Cruce / publicación</th>" not in html
    assert "Solo con cruce" not in html
    assert "<th>Responsable</th>" not in html


def test_indice_paneles_referencia_muestra_responsable_probable(
    client, login, monkeypatch
):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    datos_dir = workspace / "datos"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-10-03 15:53:56,-30.0,-71.0,30.0,2.8,ML,Coquimbo,S\n",
        encoding="utf-8",
    )
    (datos_dir / "atribucion_seisan.csv").write_text(
        "fecha_eventquery,lat_eventquery,lon_eventquery,analista,dt_seg,fuente\n"
        "2026-10-03 15:53:56,-30.0,-71.0,beto,0.0,seisan\n",
        encoding="utf-8",
    )
    (datos_dir / "atribucion_seiscomp.csv").write_text(
        "fecha_eventquery,lat_eventquery,lon_eventquery,analista,dt_seg,fuente\n"
        "2026-10-03 15:53:56,-30.0,-71.0,cris,0.0,seiscomp\n",
        encoding="utf-8",
    )
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "catalogos": {
                    "eventquery": {
                        "archivo": "datos/new_2_eventquery.csv",
                        "filas": 1,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "catalogo_eventquery"},
    ).get_data(as_text=True)

    assert "Analista probable" in html
    assert 'id="panel-filtro-analista"' in html
    assert "SeisComp: cris; Seisan: beto" in html
    assert "Cruce / publicación" not in html


def test_perfiles_grafico_incluye_la_linea_del_perfil(monkeypatch):
    monkeypatch.setattr(plots, "_perfiles", lambda: [_perfil_sintetico()])

    datos = panels.perfiles_grafico(["P001"])

    assert datos["P001"]["slab_lon"] == [-71, -71.5, -72]
    assert datos["P001"]["slab_lat"] == [-30, -30.5, -31]


def test_ruta_paneles_historico_devuelve_json(client, login, monkeypatch):
    job = _job()
    login()
    monkeypatch.setattr(
        panels,
        "perfil_historico",
        lambda perfil_id: {"id": perfil_id, "slab_p": [1.0]},
    )
    monkeypatch.setattr(
        "app.blueprints.panels.historico_datos",
        lambda _perfil: {
            "label": "Sismicidad histórica de prueba",
            "perfil": {"along": [1.0], "prof": [-2.0], "total": 1},
        },
    )

    respuesta = client.get(f"/jobs/{job.id}/paneles/historico/P001")

    assert respuesta.status_code == 200
    datos = respuesta.get_json()
    assert datos["label"] == "Sismicidad histórica de prueba"
    assert datos["perfil"]["total"] == 1


def test_ruta_paneles_historico_perfil_inexistente(client, login, monkeypatch):
    job = _job()
    login()
    monkeypatch.setattr(panels, "perfil_historico", lambda _perfil_id: None)

    respuesta = client.get(f"/jobs/{job.id}/paneles/historico/P999")

    assert respuesta.status_code == 404


def test_perfil_historico_usa_series_del_perfil(monkeypatch):
    monkeypatch.setattr(plots, "_perfiles", lambda: [_perfil_sintetico()])

    perfil = panels.perfil_historico("P001")

    assert perfil is not None
    assert perfil["id"] == "P001"
    assert perfil["slab_lon"] == [-71, -71.5, -72]
    assert perfil["slab_lat"] == [-30, -30.5, -31]


def test_ruta_paneles_eventquery_no_es_fuente_de_observaciones(client, login, monkeypatch):
    """Eventquery es referencia y no se ofrece como fuente de Observaciones."""
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones", "fuente": "eventquery"},
    ).get_data(as_text=True)

    assert "fuente=eventquery" not in html
    assert "Todas las fuentes" in html
    assert "(1 evento)" in html
    assert 'data-scroll="0"' in html

def test_ruta_paneles_tipo_sin_eventos_es_clickeable(client, login, monkeypatch):
    """Los tipos con 0 eventos también mantienen su enlace."""
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n",
        encoding="utf-8",
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones", "tipo": "repetido"},
    ).get_data(as_text=True)

    assert "tipo=repetido" in html
    assert "No hay eventos para" in html
    assert '<span class="btn btn-sm btn-outline-secondary disabled"' not in html


def _panel_con_perfil_y_territorio(monkeypatch):
    _asignacion_falsa(monkeypatch)
    job = _job()
    workspace = ruta_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    (resultados / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,revision,publicacion_probable,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,30.0,3.0,ML,,,ana\n"
        "2026-10-02 00:00:00,-40.0,-100.0,20.0,3.5,ML,,,beto\n",
        encoding="utf-8",
    )
    return job


def test_panel_muestra_mina_cercana(
    client, login, app, monkeypatch, tmp_path
):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    ruta = tmp_path / "minas.csv"
    ruta.write_text(
        "nombre,lat,lon,pais,region,comuna,tipo,estado,empresa,recurso,"
        "fuente,id_origen,nombre_fuente,dist_frontera_km\n"
        "Mina Test,-30.01,-71.01,Chile,Atacama,Diego de Almagro,"
        "Rajo abierto,Activa,,Oro,SERNAGEOMIN 2020,1,MINA TEST,\n",
        encoding="utf-8",
    )
    app.config["RCS_MINAS_CSV"] = str(ruta)
    minas.limpiar_cache()
    monkeypatch.setattr(
        "app.services.plots.proyectar_en_perfil",
        lambda *args, **kwargs: (1.0, 50.0),
    )
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento = next(
        item for item in datos["eventos"] if item["lat"] == -30.0
    )
    assert evento["mina"]["nombre"] == "Mina Test"
    assert evento["mina"]["direccion"] == "SO"
    assert evento["mina"]["along_km"] == 50.0
    assert "minas_mapa.js" in html
    assert "Mina cercana" in html
    assert 'class="col-fecha"' in html
    assert 'class="table-responsive tabla-listado-scroll"' in html
    assert 'data-tabla-scroll-listado="0"' in html
    assert "Cruce / pub." in html
    assert "Solicitud" in html
    assert "<th>Revisión</th>" not in html

    grupo = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001"
    ).get_data(as_text=True)
    assert "Mina cercana" in grupo
    assert "Mina Test" in grupo
    assert "along_km" in grupo
    assert "minas_mapa.js" in grupo
    assert 'class="col-fecha"' in grupo
    assert 'class="table-responsive tabla-listado-scroll"' in grupo
    assert "Cruce / pub." in grupo
    assert "Solicitud" in grupo
    assert "<th>Revisión</th>" not in grupo


def test_panel_con_topo_numpy_y_mina(
    client, login, app, monkeypatch, tmp_path
):
    import numpy as np

    job = _panel_con_perfil_y_territorio(monkeypatch)
    perfil = {
        "id": "P001",
        "topo_p": np.array([0.0, 100.0]),
        "topo_alt": np.array([0.0, 2000.0]),
        "slab": {
            "p": np.array([0.0, 100.0]),
            "depth": np.array([10.0, 20.0]),
        },
    }

    def _asignar_numpy(eventos):
        for evento in eventos:
            if evento["lat"] > -35:
                evento["perfil"] = "P001"
                evento["along_km"] = 50.0
                evento["sospechoso"] = False
            else:
                evento["perfil"] = None
                evento["sospechoso"] = True
        return eventos, [perfil]

    monkeypatch.setattr(panels, "_asignar", _asignar_numpy)
    ruta = tmp_path / "minas.csv"
    ruta.write_text(
        "nombre,lat,lon,pais,region,comuna,tipo,estado,empresa,recurso,"
        "fuente,id_origen,nombre_fuente,dist_frontera_km\n"
        "Mina Test,-30.01,-71.01,Chile,Atacama,Diego de Almagro,"
        "Rajo abierto,Activa,,Oro,SERNAGEOMIN 2020,1,MINA TEST,\n",
        encoding="utf-8",
    )
    app.config["RCS_MINAS_CSV"] = str(ruta)
    minas.limpiar_cache()
    monkeypatch.setattr(
        "app.services.plots.proyectar_en_perfil",
        lambda *args, **kwargs: (1.0, 50.0),
    )
    login()

    assert (
        client.get(
            f"/jobs/{job.id}/paneles",
            query_string={"dataset": "observaciones"},
        ).status_code
        == 200
    )
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento = next(
        item for item in datos["eventos"] if item["lat"] == -30.0
    )

    assert evento["mina"]["along_km"] == 50.0
    assert evento["mina"]["altitud_km"] == 1.0


def test_grupo_eventos_distingue_perfil_y_territorio():
    eventos = [
        {
            "id": "p1",
            "perfil": "P001",
            "territorio": None,
            "lat": -30.0,
            "lon": -71.0,
            "along_km": 50.0,
            "tipo_observacion": "no_actualizado",
            "sospechoso": False,
            "revision": "",
        },
        {
            "id": "t1",
            "perfil": None,
            "territorio": "Otros",
            "lat": -40.0,
            "lon": -100.0,
            "along_km": None,
            "tipo_observacion": "no_actualizado",
            "sospechoso": True,
            "revision": "",
        },
    ]
    datos = {"eventos": eventos}

    perfil = panels.grupo_eventos(datos, "perfil", "P001")
    territorio = panels.grupo_eventos(datos, "territorio", "Otros")

    assert perfil["titulo"] == "Perfil P001"
    assert [evento["id"] for evento in perfil["eventos"]] == ["p1"]
    assert territorio["titulo"] == "Territorio Otros"
    assert [evento["id"] for evento in territorio["eventos"]] == ["t1"]
    assert panels.grupo_eventos(datos, "perfil", "P999") is None
    assert panels.grupo_eventos(datos, "otro", "P001") is None


def test_resumen_grupo_png_identifica_fuente_filtros_y_conteos():
    detalle = {
        "titulo": "Perfil P001",
        "eventos": [{"id": "p1"}],
        "resumen": {
            "no_actualizados": 2,
            "repetidos": 1,
            "sospechosos": 4,
        },
    }
    resumen = panels.resumen_grupo_png(
        detalle,
        dataset="observaciones",
        dataset_titulo="Resultados",
        tipo_titulo="No actualizados",
        fuente_titulo="Seisan",
        job_id="job1",
    )

    assert resumen["filas"] == []
    assert resumen["titulo"] == "Perfil P001 · 1 evento"
    assert "Resultados · Fuente: Seisan · Tipo: No actualizados" in resumen["subtitulo"]
    assert "No actualizados: 2 | Repetidos: 1 | Sospechosos: 4" in resumen["subtitulo"]
    assert "job1" in resumen["pie"]


def test_resumen_grupo_png_catalogo_no_muestra_conteos_por_tipo():
    detalle = {
        "titulo": "Perfil P002",
        "eventos": [{"id": "c1"}, {"id": "c2"}],
        "resumen": {"sospechosos": 0},
    }
    resumen = panels.resumen_grupo_png(
        detalle,
        dataset="catalogo_seiscomp",
        dataset_titulo="Catálogo SeisComp",
        tipo_titulo="Todos los tipos",
        fuente_titulo="SeisComp",
        job_id="job2",
    )

    assert resumen["filas"] == []
    assert resumen["subtitulo"] == ["Catálogo SeisComp · Fuente: SeisComp"]
    assert not any("No actualizados" in linea for linea in resumen["subtitulo"])


def test_indice_paneles_agrega_columna_ver(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={
            "dataset": "observaciones",
            "tipo": "no_actualizado",
            "fuente": "seisan",
        },
    ).get_data(as_text=True)

    assert ">Ver</a>" in html
    assert "data-ver-grupo" in html
    assert f"/jobs/{job.id}/paneles/observaciones/perfil/P001" in html
    assert f"/jobs/{job.id}/paneles/observaciones/territorio/Otros" in html
    assert "tipo=no_actualizado" in html
    assert "fuente=seisan" in html
    assert "lista_mapa.js" in html
    assert "data-lista-mapa" in html


def test_indice_paneles_muestra_estado_en_bandeja(
    client, login, monkeypatch
):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    fake = _BandejaFakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    assert "Bandeja (0)" in html
    assert "data-bandeja-modal" in html
    assert f"/jobs/{job.id}/paneles/bandeja/fragmento" in html
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento = next(
        item for item in datos["eventos"] if item.get("evento_id")
    )
    admin = User.query.filter_by(username="tester").first()
    review_drafts.agregar(
        job.id,
        admin.id,
        {
            "fila": {
                "fuente": evento["fuente"],
                "evento": evento["evento_id"],
            },
            "assigned_to_id": admin.id,
            "kind": "solucion",
        },
    )

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    info = next(
        item["revision_info"]
        for item in datos["eventos"]
        if item.get("evento_id") == evento["evento_id"]
    )

    assert info["estado"] == "en_bandeja"
    assert info["propia"] is True
    assert "Solicitud" in html
    assert "Bandeja (1)" in html


def test_indice_paneles_serializa_fechas_de_solicitud(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento = next(
        item for item in datos["eventos"] if item.get("evento_id")
    )
    admin = User.query.filter_by(username="tester").first()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id=evento["fuente"],
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id=evento["fuente"],
            event_id=evento["evento_id"],
            source_event_id=evento.get("id_evento_fuente", ""),
            fila_catalogo=evento.get("fila_catalogo"),
            event_time=evento.get("fecha", ""),
            latitude=evento.get("lat"),
            longitude=evento.get("lon"),
        )
    )
    db.session.commit()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    )
    assert html.status_code == 200
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    info = next(
        item["revision_info"]
        for item in datos["eventos"]
        if item.get("evento_id") == evento["evento_id"]
    )
    assert info["estado"] == "notificada"
    assert isinstance(info["notificada"], str)


def test_indice_paneles_serializa_y_muestra_fecha_cierre_revision(
    client, login, monkeypatch
):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento = next(
        item
        for item in datos["eventos"]
        if item.get("evento_id") and item.get("lat") == -30.0
    )
    admin = User.query.filter_by(username="tester").first()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id=evento["fuente"],
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="cerrada",
        notified_at=utcnow(),
        closed_at=datetime(2026, 10, 15, 23, 45, tzinfo=UTC),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id=evento["fuente"],
            event_id=evento["evento_id"],
            source_event_id=evento.get("id_evento_fuente", ""),
            fila_catalogo=evento.get("fila_catalogo"),
            event_time=evento.get("fecha", ""),
            latitude=evento.get("lat"),
            longitude=evento.get("lon"),
        )
    )
    db.session.commit()

    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    info = next(
        item["revision_info"]
        for item in datos["eventos"]
        if item.get("evento_id") == evento["evento_id"]
    )
    assert info["estado"] == "cerrada"
    assert info["cerrada"].startswith("2026-10-15T23:45:00")

    grupo = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001"
    ).get_data(as_text=True)
    assert "Cerrada" in grupo
    assert "2026-10-15" in grupo


def test_indice_paneles_muestra_solicitudes_por_estado_por_grupo(
    client, login, monkeypatch
):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento_perfil = next(
        item
        for item in datos["eventos"]
        if item.get("evento_id") and item.get("lat") == -30.0
    )
    evento_territorio = next(
        item
        for item in datos["eventos"]
        if item.get("evento_id") and item.get("lat") != -30.0
    )
    admin = User.query.filter_by(username="tester").first()

    def crear_solicitud(evento, estado):
        solicitud = ReviewRequest(
            job_id=job.id,
            source_id=evento["fuente"],
            created_by_id=admin.id,
            assigned_to_id=admin.id,
            status=estado,
            notified_at=utcnow(),
            closed_at=utcnow() if estado == "cerrada" else None,
            report_format="pdf",
        )
        db.session.add(solicitud)
        db.session.flush()
        db.session.add(
            ReviewRequestEvent(
                request_id=solicitud.id,
                source_id=evento["fuente"],
                event_id=evento["evento_id"],
                source_event_id=evento.get("id_evento_fuente", ""),
                fila_catalogo=evento.get("fila_catalogo"),
                event_time=evento.get("fecha", ""),
                latitude=evento.get("lat"),
                longitude=evento.get("lon"),
            )
        )
        db.session.commit()
        return solicitud

    en_proceso = crear_solicitud(evento_perfil, "en_proceso")
    notificada = crear_solicitud(evento_perfil, "notificada")
    cerrada = crear_solicitud(evento_perfil, "cerrada")
    borrador = crear_solicitud(evento_territorio, "borrador")

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    assert "Solicitudes" in html
    assert "Notif. 1" in html
    assert "Proc. 1" in html
    assert "Cerr. 1" in html
    assert "Borr. 1" in html
    assert "Notificada 1" in html
    assert "En proceso 1" in html
    assert "Cerrada 1" in html
    assert "Sin solicitudes de revisión" not in html

    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    info = next(
        item
        for item in datos["eventos"]
        if item.get("evento_id") == evento_perfil["evento_id"]
    )
    estados = {
        solicitud["id"]: solicitud["estado"]
        for solicitud in info["revision_solicitudes"]
    }
    assert estados == {
        en_proceso.id: "en_proceso",
        notificada.id: "notificada",
        cerrada.id: "cerrada",
    }
    info_territorio = next(
        item
        for item in datos["eventos"]
        if item.get("evento_id") == evento_territorio["evento_id"]
    )
    assert info_territorio["revision_solicitudes"] == [
        {
            "id": borrador.id,
            "estado": "borrador",
            "etiqueta": "Borrador",
            "job_id": job.id,
            "otro_trabajo": False,
        }
    ]


def test_indice_paneles_grupos_reflejan_filtros(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    def cargar(**parametros):
        html = client.get(
            f"/jobs/{job.id}/paneles",
            query_string={"dataset": "observaciones", **parametros},
        ).get_data(as_text=True)
        datos = _datos_panel(
            client,
            job.id,
            {"dataset": "observaciones", **parametros},
        )
        return datos, html

    datos, html = cargar(sospechosos="1")
    perfil = next(
        item for item in datos["perfiles"] if item["id"] == "P001"
    )
    territorio = next(
        item for item in datos["territorios"] if item["nombre"] == "Otros"
    )
    assert datos["total_visible"] == 1
    assert datos["sospechosos_visible"] == 1
    assert perfil["visibles"]["eventos"] == 0
    assert perfil["visibles"]["sospechosos"] == 0
    assert territorio["visibles"]["eventos"] == 1
    assert territorio["visibles"]["sospechosos"] == 1
    assert "opacity-50" in html
    enlace = re.search(
        r'<a[^>]+data-ver-grupo[^>]+href="([^"]+)"', html
    )
    assert enlace
    parametros_enlace = parse_qs(
        urlparse(enlace.group(1).replace("&amp;", "&")).query
    )
    assert parametros_enlace["sospechosos"] == ["1"]

    datos, _html = cargar(analista="ana")
    perfil = next(
        item for item in datos["perfiles"] if item["id"] == "P001"
    )
    territorio = next(
        item for item in datos["territorios"] if item["nombre"] == "Otros"
    )
    assert datos["total_visible"] == 1
    assert perfil["visibles"]["eventos"] == 1
    assert territorio["visibles"]["eventos"] == 0


def test_resumir_visibles_conserva_grupos_vacios_y_cuenta_cruce():
    datos = {
        "perfiles": [{"id": "P001"}, {"id": "P002"}],
        "territorios": [{"nombre": "Otros"}],
    }
    eventos = [
        {
            "perfil": "P001",
            "territorio": None,
            "lat": -30.0,
            "lon": -71.0,
            "along_km": 50.0,
            "tipo_observacion": "no_actualizado",
            "revision": "Alta",
            "sospechoso": False,
            "cruce_eventquery": "con_cruce",
        },
        {
            "perfil": "P002",
            "territorio": None,
            "lat": -31.0,
            "lon": -72.0,
            "along_km": 80.0,
            "tipo_observacion": "no_actualizado",
            "revision": "",
            "sospechoso": True,
            "cruce_eventquery": "sin_cruce",
        },
    ]

    resumen = panels.resumir_visibles(datos, eventos)

    assert resumen["total"] == 2
    assert resumen["perfiles"][0]["visibles"]["eventos"] == 1
    assert resumen["perfiles"][0]["visibles"]["con_cruce"] == 1
    assert resumen["perfiles"][0]["visibles"]["altas"] == 1
    assert resumen["perfiles"][1]["visibles"]["eventos"] == 1
    assert resumen["perfiles"][1]["visibles"]["con_cruce"] == 0
    assert resumen["territorios"][0]["visibles"]["eventos"] == 0
    assert resumen["territorios"][0]["visibles"]["con_cruce"] == 0
    assert resumen["territorios"][0]["visibles"]["sospechosos"] == 0


def test_grupo_aplica_filtro_sospechosos_y_conserva_filtros(
    client, login, monkeypatch
):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001",
        query_string={"sospechosos": "1"},
    ).get_data(as_text=True)

    assert 'id="grupo-sospechosos"' in html
    assert "No hay eventos sospechosos en este grupo." in html
    assert "0 evento" in html

    html = client.get(
        f"/jobs/{job.id}/paneles/observaciones/territorio/Otros",
        query_string={"sospechosos": "1", "analista": "beto"},
    ).get_data(as_text=True)

    assert "No hay eventos sospechosos en este grupo." not in html
    assert "beto" in html


def test_png_grupo_aplica_filtros(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    capturado = {}

    def falso_generar(workspace, eventos, fuente, resumen, cache_key, modo):
        capturado["eventos"] = eventos
        capturado["resumen"] = resumen
        return b"png"

    monkeypatch.setattr(plots, "generar_mapa_grupo", falso_generar)
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001/mapa.png",
        query_string={"sospechosos": "1"},
    )

    assert respuesta.status_code == 200
    assert capturado["eventos"] == []
    assert capturado["resumen"]["titulo"] == "Perfil P001 · 0 eventos"


def test_indice_paneles_preselecciona_grupo(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={
            "dataset": "observaciones",
            "grupo": "perfil",
            "ident": "P001",
        },
    ).get_data(as_text=True)

    assert 'data-grupo-inicial="perfil"' in html
    assert 'data-ident-inicial="P001"' in html


def test_indice_paneles_vuelve_al_grupo_del_evento(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    assert (
        client.get(
            f"/jobs/{job.id}/paneles",
            query_string={
                "dataset": "observaciones",
                "analista": "ana",
                "cruce": "1",
            },
        ).status_code
        == 200
    )
    datos = _datos_panel(
        client,
        job.id,
        {"dataset": "observaciones", "analista": "ana", "cruce": "1"},
    )

    por_grupo = {
        ("perfil" if evento.get("perfil") else "territorio"): evento
        for evento in datos["eventos"]
    }
    esperados = {
        "perfil": ("perfil", "P001"),
        "territorio": ("territorio", "Otros"),
    }
    for tipo, (grupo, ident) in esperados.items():
        evento = por_grupo[tipo]
        for campo in ("url", "revision_url"):
            destino = urlparse(evento[campo])
            volver = parse_qs(destino.query)["volver"][0]
            parametros = parse_qs(urlparse(volver).query)
            assert parametros["grupo"] == [grupo]
            assert parametros["ident"] == [ident]
            assert parametros["analista"] == ["ana"]
            assert parametros["cruce"] == ["1"]

    perfil = por_grupo["perfil"]
    detalle = client.get(perfil["url"]).get_data(as_text=True)
    volver = re.search(
        r'href="([^"]*paneles[^"]*)"[^>]*>\s*Volver al listado',
        detalle,
    )
    assert volver
    regreso = client.get(
        volver.group(1).replace("&amp;", "&")
    ).get_data(as_text=True)
    assert 'data-grupo-inicial="perfil"' in regreso
    assert 'data-ident-inicial="P001"' in regreso


def _preparar_calidad_y_senal(job):
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"),
        [
            {
                "source_id": "seisan",
                "event_id": "seisan:000000",
                "source_event_id": "0",
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 3.0,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            },
            {
                "source_id": "seisan",
                "event_id": "seisan:000001",
                "source_event_id": "1",
                "event_time": "2026-10-02 00:00:00",
                "latitude": -40.0,
                "longitude": -100.0,
                "depth_km": 20.0,
                "magnitude": 3.5,
                "magnitude_type": "ML",
                "analyst": "beto",
                "raw_index": 1,
                "raw": {},
            },
        ],
    )
    detalle = [
        {
            "network": "C1",
            "station": "V18A",
            "distance_km": 54.2,
        },
        {
            "network": "C1",
            "station": "V01A",
            "distance_km": 70.0,
        },
    ]
    ruta_picks = picks_coverage.ruta(workspace, "seisan")
    with ruta_picks.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=picks_coverage.CAMPOS)
        escritor.writeheader()
        escritor.writerow(
            {
                "fuente": "seisan",
                "evento": "seisan:000000",
                "id_evento_fuente": "0",
                "fecha_hora": "2026-10-01 00:00:00",
                "latitud": -30.0,
                "longitud": -71.0,
                "profundidad_km": 30.0,
                "magnitud": 3.0,
                "analista": "ana",
                "fila_catalogo": "0",
                "n_usadas": "5",
                "sin_picar_n": "60",
                "no_usadas_n": "2",
                "fases_no_usadas_n": "1",
                "total_n": "62",
                "min_distancia_km": "54.2",
                "prioridad": "Alta",
                "estaciones": "C1.V18A 54.2 km sin picar",
                "detalle": json.dumps(detalle),
                "fases_no_usadas": "[]",
                "senal_n": "2",
                "senal_estaciones": "C1.V18A (1-10,2-15); C1.V01A (2-8)",
                "senal_estado": "analizado",
                "senal_actualizado": "2026-11-30T12:00:00+00:00",
                "actualizado": "2026-11-30T12:00:00+00:00",
            }
        )
        escritor.writerow(
            {
                "fuente": "seisan",
                "evento": "seisan:000001",
                "id_evento_fuente": "1",
                "fecha_hora": "2026-10-02 00:00:00",
                "latitud": -40.0,
                "longitud": -100.0,
                "profundidad_km": 20.0,
                "magnitud": 3.5,
                "analista": "beto",
                "fila_catalogo": "1",
                "n_usadas": "4",
                "sin_picar_n": "10",
                "no_usadas_n": "0",
                "fases_no_usadas_n": "0",
                "total_n": "10",
                "min_distancia_km": "80.0",
                "prioridad": "Media",
                "estaciones": "C1.V02A 80.0 km sin picar",
                "detalle": "[]",
                "fases_no_usadas": "[]",
                "senal_n": "0",
                "senal_estaciones": "",
                "senal_estado": "pendiente",
                "senal_actualizado": "",
                "actualizado": "2026-11-30T12:00:00+00:00",
            }
        )

    fila = {campo: "" for campo in indicios.CAMPOS_EVENTO}
    fila.update(
        {
            "fuente": "seisan",
            "evento": "seisan:000000",
            "fecha_hora": "2026-10-01 00:00:00",
            "fila_catalogo": "0",
            "cruce_eventquery": "con_cruce",
            "fuerza": "fuerte",
            "prioridad": "Alta",
            "patron": "residual_alto",
            "contexto": "fuerte",
            "n_disponibles": "12",
            "n_usadas": "5",
            "max_residual_usado": "0.8",
            "wadati_n": "4",
            "wadati_vp_vs": "1.75",
            "wadati_r2": "0.98",
            "wadati_dispersion": "0.1",
            "wadati_calidad": "consistente",
            "sospechoso": "No",
        }
    )
    fila_normal = {campo: "" for campo in indicios.CAMPOS_EVENTO}
    fila_normal.update(
        {
            "fuente": "seisan",
            "evento": "seisan:000001",
            "fecha_hora": "2026-10-02 00:00:00",
            "fila_catalogo": "1",
            "cruce_eventquery": "sin_cruce",
            "fuerza": "",
            "prioridad": "Informativa",
            "patron": "sin_patron",
            "contexto": "débil",
            "n_disponibles": "10",
            "n_usadas": "4",
            "max_residual_usado": "0.2",
            "wadati_n": "2",
            "wadati_calidad": "insuficiente",
            "sospechoso": "No",
        }
    )
    ruta_indicios = indicios.ruta_eventos(workspace, "seisan")
    ruta_indicios.parent.mkdir(parents=True, exist_ok=True)
    with ruta_indicios.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(
            archivo, fieldnames=indicios.CAMPOS_EVENTO
        )
        escritor.writeheader()
        escritor.writerow(fila)
    with indicios.ruta_calidad(workspace, "seisan").open(
        "w", encoding="utf-8", newline=""
    ) as archivo:
        escritor = csv.DictWriter(
            archivo, fieldnames=indicios.CAMPOS_EVENTO
        )
        escritor.writeheader()
        escritor.writerow(fila)
        escritor.writerow(fila_normal)


def test_paneles_muestra_calidad_y_senal(client, login, monkeypatch):
    monkeypatch.setattr(
        "app.blueprints.panels.availability.configurada", lambda: True
    )
    job = _panel_con_perfil_y_territorio(monkeypatch)
    _preparar_calidad_y_senal(job)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    assert datos["mostrar_cruce"] is True
    evento = next(
        item for item in datos["eventos"] if item["evento_id"] == "seisan:000000"
    )
    assert evento["n_disponibles"] == "12"
    assert evento["n_usadas"] == "5"
    assert evento["contexto"] == "fuerte"
    assert evento["wadati_calidad"] == "consistente"
    assert evento["max_residual_usado"] == "0.8"
    assert evento["picks_total"] == 62
    assert evento["picks_senal_n"] == 2
    assert evento["picks_senal_estado"] == "analizado"
    assert evento["evento"] == "seisan:000000"
    assert evento["id_evento_fuente"] == "0"
    assert "C1.V18A" in evento["picks_senal_estaciones"]
    assert evento["picks_distancias"]["C1.V18A"] == 54.2
    assert "Analizar señal" in html
    assert "Solo con cruce" in html
    assert "Analista" in html
    assert 'id="panel-filtro-analista"' in html
    assert '<option value="ana"' in html
    assert '<option value="beto"' in html

    html_ana = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones", "analista": "ana"},
    ).get_data(as_text=True)
    assert re.search(
        r'<option value="ana"\s+selected>', html_ana
    )

    pendiente = next(
        item for item in datos["eventos"] if item["evento_id"] == "seisan:000001"
    )
    assert pendiente["senal_pendiente"] is True
    assert pendiente["picks_senal_estado"] == "pendiente"
    assert pendiente["patron"] == "sin_patron"
    assert pendiente["contexto"] == "débil"
    assert pendiente["max_residual_usado"] == "0.2"
    assert pendiente["wadati_calidad"] == "insuficiente"

    grupo = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001"
    ).get_data(as_text=True)
    assert "2 P+S" in grupo
    assert "C1.V18A (1-10,2-15)" in grupo
    assert "data-senal-detalle=" in grupo
    assert "<th>Evento</th>" in grupo
    assert "seisan:000000" in grupo
    assert "Consistente" in grupo
    assert "Con cruce" in grupo
    assert "Analista" in grupo
    assert "grupo-solo-cruce" in grupo

    grupo_filtrado = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001",
        query_string={"cruce": "1", "analista": "ana"},
    ).get_data(as_text=True)
    assert "2 P+S" in grupo_filtrado
    assert 'id="grupo-filtro-analista"' in grupo_filtrado
    enlace_detalle = re.search(
        r'href="([^"]*/resultados/[^"]*)"', grupo_filtrado
    )
    assert enlace_detalle
    volver_grupo = parse_qs(
        urlparse(enlace_detalle.group(1).replace("&amp;", "&")).query
    )["volver"][0]
    parametros_grupo = parse_qs(urlparse(volver_grupo).query)
    assert parametros_grupo["cruce"] == ["1"]
    assert parametros_grupo["analista"] == ["ana"]

    grupo_ana = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001",
        query_string={"analista": "ana"},
    ).get_data(as_text=True)
    assert "2 P+S" in grupo_ana
    assert "No hay eventos de ana" not in grupo_ana

    grupo_beto = client.get(
        f"/jobs/{job.id}/paneles/observaciones/territorio/Otros",
        query_string={"analista": "beto"},
    ).get_data(as_text=True)
    assert "señal pendiente" in grupo_beto
    assert "Informativa" in grupo_beto
    assert "Prioridad informativa: sin acción prioritaria inmediata" in grupo_beto
    assert "No hay eventos de beto" not in grupo_beto

    territorio = client.get(
        f"/jobs/{job.id}/paneles/observaciones/territorio/Otros"
    ).get_data(as_text=True)
    assert "señal pendiente" in territorio
    assert 'data-senal-evento="seisan:000001"' in territorio
    assert "Analizar" in territorio

    territorio_filtrado = client.get(
        f"/jobs/{job.id}/paneles/observaciones/territorio/Otros",
        query_string={"cruce": "1"},
    ).get_data(as_text=True)
    assert "No hay eventos con cruce en este grupo." in territorio_filtrado


def test_indice_paneles_ignora_grupo_inexistente(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={
            "dataset": "observaciones",
            "grupo": "perfil",
            "ident": "P999",
        },
    ).get_data(as_text=True)

    assert 'data-grupo-inicial=""' in html
    assert 'data-ident-inicial=""' in html


def test_ruta_detalle_grupo_perfil(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001"
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Perfil P001" in html
    assert "Descargar PNG" in html
    assert 'id="mapa-datos"' in html
    assert 'id="mapa-detalle"' in html
    assert 'id="perfil-detalle"' in html
    assert "mapa_detalle.js" in html
    assert "regiones_mapa.js" in html
    assert 'id="detalle-evento-panel"' in html
    assert 'id="detalle-evento-contenido"' in html
    assert "data-url-regiones" in html
    assert "lista_mapa.js" in html
    assert "data-lista-mapa" in html
    assert "data-clave=" in html
    assert "volver_etiqueta=Volver+al+listado" in html
    assert "Solicitar revisión" in html
    assert re.search(r">\s*Revisión\s*</a>", html)
    assert 'class="acciones-lista"' in html
    assert "/revisar" in html
    volver_paneles = re.search(
        r'href="([^"]*paneles[^"]*)"[^>]*>\s*Volver a Paneles',
        html,
    )
    assert volver_paneles
    parametros = parse_qs(
        urlparse(volver_paneles.group(1).replace("&amp;", "&")).query
    )
    assert parametros["grupo"] == ["perfil"]
    assert parametros["ident"] == ["P001"]
    enlaces_ver = re.findall(r'<a[^>]*>\s*Ver\s*</a>', html)
    assert enlaces_ver
    assert all("target=" not in enlace for enlace in enlaces_ver)
    enlace = re.search(
        r'href="([^"]*/resultados/[^"]*)"', html
    )
    assert enlace
    href = enlace.group(1).replace("&amp;", "&")
    assert "sel=" in href or "sel%3D" in href
    detalle = client.get(href).get_data(as_text=True)
    assert "Volver al listado" in detalle
    volver = re.search(
        r'href="([^"]*paneles[^"]*)"[^>]*>\s*Volver al listado',
        detalle,
    )
    assert volver
    grupo = client.get(
        volver.group(1).replace("&amp;", "&")
    ).get_data(as_text=True)
    assert "table-active" in grupo
    assert 'data-clave-inicial=""' not in grupo
    assert "data-clave-inicial=" in grupo
    assert "paneles.js" not in html
    assert 'id="grupo-descargar-csv"' in html
    assert "/paneles/observaciones/perfil/P001" in html
    datos_mapa = json.loads(
        re.search(
            r'<script type="application/json" id="mapa-datos">(.*?)</script>',
            html,
            re.S,
        ).group(1)
    )
    assert any(punto.get("url") for punto in datos_mapa)
    assert 'id="controles-estaciones-mapa"' not in html
    assert 'id="btn-propagacion"' not in html
    assert 'id="btn-propagacion-consultar"' not in html
    assert 'id="consulta-ondas-indicador"' not in html
    assert 'id="leyenda-estados-estaciones"' not in html
    assert 'id="perfil-estaciones-nota"' not in html
    assert 'id="propagacion-mostrar-p"' not in html


def test_ruta_detalle_grupo_territorio_sin_perfil(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/observaciones/territorio/Otros"
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Territorio Otros" in html
    assert 'id="mapa-detalle"' in html
    assert "Sin perfil asignado" in html
    assert "Perfil no disponible" in html
    assert "mapa_detalle.js" in html
    assert 'id="detalle-evento-panel"' in html
    assert "paneles.js" not in html
    assert "/paneles/observaciones/territorio/Otros" in html
    assert 'id="controles-estaciones-mapa"' not in html
    assert 'id="btn-propagacion"' not in html
    assert 'id="btn-propagacion-consultar"' not in html
    assert 'id="consulta-ondas-indicador"' not in html
    assert 'id="leyenda-estados-estaciones"' not in html
    assert 'id="perfil-estaciones-nota"' not in html
    assert 'id="propagacion-mostrar-p"' not in html


def test_ruta_detalle_grupo_inexistente(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    assert (
        client.get(
            f"/jobs/{job.id}/paneles/observaciones/perfil/P999"
        ).status_code
        == 404
    )


def test_ruta_png_grupo_no_incluye_filas_de_eventos(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()
    capturado = {}

    def falso(workspace, eventos, fuente, resumen, cache_key, modo="auto"):
        capturado.update(
            {
                "eventos": eventos,
                "fuente": fuente,
                "resumen": resumen,
                "cache_key": cache_key,
                "modo": modo,
            }
        )
        return b"\x89PNG\r\n\x1a\n" + b"0" * 32

    monkeypatch.setattr(plots, "generar_mapa_grupo", falso)

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001/mapa.png",
        query_string={"tipo": "no_actualizado", "fuente": "seisan"},
    )

    assert respuesta.status_code == 200
    assert respuesta.mimetype == "image/png"
    assert capturado["modo"] == "auto"
    assert capturado["resumen"]["filas"] == []
    assert "Fuente: Seisan" in capturado["resumen"]["subtitulo"][0]
    assert "Tipo: No actualizados" in capturado["resumen"]["subtitulo"][0]
    assert "No actualizados: 1" in capturado["resumen"]["subtitulo"][1]
    assert capturado["eventos"][0]["latitud"] == -30.0
    assert "no_actualizado" in capturado["cache_key"]


def test_ruta_png_grupo_territorio_fuerza_planta(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()
    capturado = {}

    def falso(workspace, eventos, fuente, resumen, cache_key, modo="auto"):
        capturado["modo"] = modo
        return b"\x89PNG\r\n\x1a\n" + b"0" * 32

    monkeypatch.setattr(plots, "generar_mapa_grupo", falso)

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/observaciones/territorio/Otros/mapa.png"
    )

    assert respuesta.status_code == 200
    assert capturado["modo"] == "planta"


def test_ruta_detalle_grupo_respeta_mapa_offline(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    html = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)

    assert 'data-modo="offline"' in html
    assert 'id="mapa-modo-badge"' in html
    assert 'id="mapa-aviso-texto"' in html
    assert 'id="mapa-datos"' in html
    assert 'id="perfil-datos"' in html
    assert "mapa_detalle.js" in html


def test_volver_panel_acepta_destino_validado(app):
    from app.blueprints.panels import _volver_etiqueta, _volver_panel

    job = _job()
    assert (
        _volver_panel(job, {"volver": "/jobs/x/resultados"})
        == "/jobs/x/resultados"
    )
    assert _volver_panel(job, {"volver": "//evil.example"}).endswith(
        f"/jobs/{job.id}/paneles"
    )
    assert (
        _volver_etiqueta({"volver_etiqueta": "Volver al evento"})
        == "Volver al evento"
    )


def test_contexto_publicacion_usa_atribucion_fuera_de_sin_cruce(app):
    from app.blueprints.panels import _contexto_publicacion

    job = _job()
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000000",
                "source_event_id": "0",
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "",
                "raw_index": 0,
                "raw": {"Referencia": "Prueba"},
            }
        ],
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"),
        [
            {
                "source_id": "seisan",
                "event_id": "seisan:000000",
                "source_event_id": "0",
                "event_time": "2026-10-01 00:00:04",
                "latitude": -30.02,
                "longitude": -71.02,
                "depth_km": 18.0,
                "magnitude": 3.0,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )
    (workspace / "datos" / "atribucion_seisan.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,N,"
        "2026-10-01 00:00:04,-30.02,-71.02,18.0,3.0,ML,ana,"
        "4.0,0.02,0.02,2.9,1,seisan\n",
        encoding="utf-8",
    )

    contexto = _contexto_publicacion(job, 0)

    assert contexto is not None
    assert contexto["candidato"]["evento_local"] == "seisan:000000"
    assert contexto["candidato"]["analista"] == "ana"
    assert contexto["cruce"] == "con_cruce"
    assert "atribución" in contexto["grupo"]["criterio"]["texto"]


def test_aplicar_senal_completa_distancias_desde_canonicos():
    from app.blueprints.panels import _aplicar_senal

    class Resultado:
        detalle = {
            "claras": {"C1.LEJANA": ["1-10"]},
            "distancias": {"C1.LEJANA": 350.0},
            "origenes": {"C1.LEJANA": "sin_picar"},
        }
        senal_n = 1
        senal_estaciones = "C1.LEJANA (1-10)"
        estado = "analizado"
        analizado_en = None

    datos = {
        "picks_total": 3,
        "picks_distancias": {"C1.CERCA": 50.0},
        "picks_senal_estado": "analizado",
    }
    resultado = _aplicar_senal(
        datos,
        Resultado(),
        {"C1.LEJANA": 340.0, "C1.CERCA": 50.0},
    )

    assert resultado["picks_distancias"]["C1.LEJANA"] == 350.0
    assert resultado["picks_distancias"]["C1.CERCA"] == 50.0
    assert (
        resultado["picks_senal_detalle"]["distancias"]["C1.LEJANA"]
        == 350.0
    )


def test_aplicar_senal_sin_resultado_conserva_distancias():
    from app.blueprints.panels import _aplicar_senal

    datos = {
        "picks_total": 2,
        "picks_distancias": {"C1.CERCA": 50.0},
        "picks_senal_estado": "pendiente",
    }
    resultado = _aplicar_senal(
        datos, None, {"C1.LEJANA": 340.0}
    )

    assert resultado["picks_distancias"]["C1.LEJANA"] == 340.0
    assert resultado["picks_distancias"]["C1.CERCA"] == 50.0


def test_paneles_muestra_solicitudes_de_otro_trabajo(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"),
        [
            {
                "source_id": "seisan",
                "event_id": "seisan:000000",
                "source_event_id": "seisan-local-1",
                "raw_index": 0,
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 3.0,
                "magnitude_type": "ML",
            }
        ],
    )
    login()
    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    evento = next(
        item for item in datos["eventos"] if item.get("lat") == -30.0
    )
    admin = User.query.filter_by(username="tester").first()
    job_anterior = _job()

    def crear_solicitud(estado):
        solicitud = ReviewRequest(
            job_id=job_anterior.id,
            source_id=evento["fuente"],
            created_by_id=admin.id,
            assigned_to_id=admin.id,
            status=estado,
            notified_at=utcnow(),
            closed_at=utcnow() if estado == "cerrada" else None,
            report_format="pdf",
        )
        db.session.add(solicitud)
        db.session.flush()
        db.session.add(
            ReviewRequestEvent(
                request_id=solicitud.id,
                source_id=evento["fuente"],
                event_id=evento["evento_id"],
                source_event_id=evento.get("id_evento_fuente", ""),
                fila_catalogo=evento.get("fila_catalogo"),
                event_time=evento.get("fecha", ""),
                latitude=evento.get("lat"),
                longitude=evento.get("lon"),
                depth_km=30.0,
                magnitude=3.0,
            )
        )
        db.session.commit()
        return solicitud

    notificada = crear_solicitud("notificada")
    cerrada = crear_solicitud("cerrada")

    html = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    assert "Notif. 1" in html
    assert "Cerr. 1" in html

    datos = _datos_panel(client, job.id, {"dataset": "observaciones"})
    info = next(
        item
        for item in datos["eventos"]
        if item.get("evento_id") == evento["evento_id"]
    )
    assert info["revision_info"]["estado"] == "notificada"
    assert info["revision_info"]["otro_trabajo"] is True
    assert {
        solicitud["id"] for solicitud in info["revision_solicitudes"]
    } == {notificada.id, cerrada.id}
    assert all(
        solicitud["otro_trabajo"]
        for solicitud in info["revision_solicitudes"]
    )

    grupo = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001"
    ).get_data(as_text=True)
    assert "Notificada" in grupo
    assert "Cerrada" in grupo
    assert f"Trabajo {job_anterior.id[:8]}" in grupo
    assert "solicitud relacionada" in grupo


def test_paneles_fija_columna_fecha_en_listados(client, login, monkeypatch):
    job = _panel_con_perfil_y_territorio(monkeypatch)
    login()

    indice = client.get(
        f"/jobs/{job.id}/paneles",
        query_string={"dataset": "observaciones"},
    ).get_data(as_text=True)
    assert 'tabla-paneles-fija con-seleccion' in indice

    grupo = client.get(
        f"/jobs/{job.id}/paneles/observaciones/perfil/P001"
    ).get_data(as_text=True)
    assert (
        'class="table table-sm table-hover align-middle mb-0 '
        'tabla-paneles-fija"'
    ) in grupo
    assert "tabla-paneles-fija con-seleccion" not in grupo
