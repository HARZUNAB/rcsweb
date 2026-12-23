"""Pruebas de las rutas de tabla, filtros y exportación."""

from __future__ import annotations

import csv
import json
import re
from datetime import UTC, datetime, timedelta

from bs4 import BeautifulSoup

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import (
    Job,
    JobSource,
    ReviewRequest,
    ReviewRequestEvent,
    User,
    nuevo_uuid,
    utcnow,
)
from app.services import picks_coverage
from app.services.workspace import crear_workspace, ruta_workspace


def _job_con_tabla(login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    workspace = crear_workspace(job.id)
    (workspace / "resultados").mkdir(parents=True, exist_ok=True)
    (workspace / "resultados" / "no_publicados_seisan.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista,"
        "Publicado_en,Estado,Dt_otra_seg,Dist_otra_km,Analista_otra\n"
        "0,2026-10-01 00:00:00,-30.000,-71.000,10.0,2.5,ML,ana,,Sin coincidencia,,,\n"
        "1,2026-10-02 00:00:00,-25.000,-70.000,20.0,3.5,ML,beto,,Sin coincidencia,,,\n",
        encoding="utf-8",
    )
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {"seisan": {"archivo": "no_publicados_seisan.csv", "filas": 2}},
                "no_actualizados": {},
                "repetidos": {},
                "catalogos": {"seisan": {"archivo": "datos/salida_collect.csv", "filas": 4}},
            }
        ),
        encoding="utf-8",
    )
    return job


def _perfil_falso() -> dict:
    return {
        "id": "P001",
        "topo_p": [0.0, 100.0],
        "topo_alt": [0.0, 0.0],
        "slab_lon": [-71.0, -71.5],
        "slab_lat": [-30.0, -30.5],
        "slab_p": [0.0, 100.0],
        "slab_depth": [10.0, 20.0],
        "eventos": [],
    }


def test_tabla_no_publicados_muestra_estado_revision(client, login):
    job = _job_con_tabla(login)
    admin = User.query.filter_by(username="tester").first()
    analista = User(username="mdur", role="analista", analyst_code="mdur")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.flush()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="seisan",
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status="notificada",
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="seisan",
            event_id="seisan:000001",
            source_event_id="seisan:000001",
            fila_catalogo=0,
            event_time="2026-10-01 00:00:00",
            latitude=-30.0,
            longitude=-71.0,
        )
    )
    db.session.commit()

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados?fuente=seisan"
    ).get_data(as_text=True)

    assert "Solicitud" in html
    assert "Notificada" in html
    assert "tester" in html
    assert "mdur" in html


def test_tabla_resultados_usa_boton_revision_compacto(client, login):
    job = _job_con_tabla(login)
    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados?fuente=seisan"
    ).get_data(as_text=True)
    assert "title=\"Solicitar revisión\"" in html
    assert re.search(r">\s*Revisión\s*</a>", html)
    assert 'class="acciones-lista"' in html
    assert f"/jobs/{job.id}/resultados/no_publicados/seisan/0/revisar" in html


def test_detalle_no_publicado_envia_a_ver_revision(client, login):
    job = _job_con_tabla(login)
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
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0"
    ).get_data(as_text=True)

    assert "Solicitar revisión" in html
    assert (
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0/revisar" in html
    )


def test_tabla_y_detalle_muestran_id_de_fuente(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"),
        [
            {
                "source_id": "seisan",
                "event_id": "seisan:000000",
                "source_event_id": "SEIS-000000",
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            },
            {
                "source_id": "seisan",
                "event_id": "seisan:000001",
                "source_event_id": "SEIS-000001",
                "event_time": "2026-10-02 00:00:00",
                "latitude": -25.0,
                "longitude": -70.0,
                "depth_km": 20.0,
                "magnitude": 3.5,
                "magnitude_type": "ML",
                "analyst": "beto",
                "raw_index": 1,
                "raw": {},
            },
        ],
    )

    tabla = client.get(
        f"/jobs/{job.id}/resultados/no-publicados?fuente=seisan"
    ).get_data(as_text=True)
    assert "SEIS-000000" in tabla
    assert "seisan:000000" in tabla
    assert "SEIS-000001" in tabla
    assert "seisan:000001" in tabla

    detalle = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0"
    ).get_data(as_text=True)
    assert "Evento:" in detalle
    assert "ID de fuente:" in detalle
    assert "seisan:000000" in detalle
    assert "SEIS-000000" in detalle


def test_exportacion_incluye_id_de_fuente_e_interno(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"),
        [
            {
                "source_id": "seisan",
                "event_id": "seisan:000000",
                "source_event_id": "SEIS-000000",
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/exportar"
        "?fuente=seisan&todo=1"
    )
    assert respuesta.status_code == 200
    texto = respuesta.data.decode("utf-8-sig")
    cabecera = texto.splitlines()[0]
    assert cabecera.startswith("ID_fuente,ID_interno,")
    assert "SEIS-000000" in texto
    assert "seisan:000000" in texto


def test_eventquery_sin_id_de_fuente_usa_el_interno(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    datos_dir = workspace / "datos"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-10-03 15:53:56,-29.519,-72.594,30.0,2.8,ML,Coquimbo,S\n",
        encoding="utf-8",
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000000",
                "source_event_id": "",
                "event_time": "2026-10-03 15:53:56",
                "latitude": -29.519,
                "longitude": -72.594,
                "depth_km": 30.0,
                "magnitude": 2.8,
                "magnitude_type": "ML",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )
    ruta_indice = workspace / "resultados" / "indice.json"
    indice = json.loads(ruta_indice.read_text(encoding="utf-8"))
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/new_2_eventquery.csv",
        "filas": 1,
    }
    ruta_indice.write_text(json.dumps(indice), encoding="utf-8")

    tabla = client.get(
        f"/jobs/{job.id}/catalogos?catalogo=eventquery"
    ).get_data(as_text=True)
    assert "eventquery:000000" in tabla

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    ).get_data(as_text=True)
    assert "eventquery:000000" in detalle
    assert "ID de fuente:" in detalle
    assert "<code>—</code>" in detalle



    job = _job_con_tabla(login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan", "f_Mag.": ">=3"},
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "beto" in html
    assert ">ana<" not in html
    assert "Descargar filtrado (1)" in html
    assert "catálogo: 4" in html
    assert "¿Qué significan estos resultados?" in html


def _job_repetidos(login):
    job = _job_con_tabla(login)
    db.session.add_all(
        [
            JobSource(
                job_id=job.id,
                kind="seiscomp",
                alias="SeisComp",
                format="seiscomp",
                role="local_principal",
                priority=1,
            ),
            JobSource(
                job_id=job.id,
                kind="seisan",
                alias="Seisan",
                format="seisan",
                role="local_secundaria",
                priority=2,
            ),
        ]
    )
    db.session.commit()
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "repetidos_publica_amplio.csv").write_text(
        "fecha_hora,latitud,longitud,prof,mag,tipomag,referencia,percibido,"
        "analista_seisan,analista_seiscomp\n"
        "2026-10-01 00:00:00,-30.000,-71.000,10.0,2.5,ML,Prueba,f,ana,beto\n",
        encoding="utf-8",
    )
    return job


def test_tabla_excluidos_lista_sin_mapa_ni_miniaturas(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "excluidos.csv").write_text(
        ",Fecha_Hora,Analista\n"
        "0,2026-10-01  00:00:00,ana\n"
        "1,2026-10-02  03:04:05,beto\n",
        encoding="utf-8",
    )

    respuesta = client.get(f"/jobs/{job.id}/resultados/excluidos")

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    sopa = BeautifulSoup(html, "html.parser")
    tabla = sopa.select_one("table.tabla-excluidos")
    assert tabla is not None
    encabezados = [
        th.get_text(" ", strip=True)
        for th in tabla.select("thead tr:first-child th")
    ]
    assert encabezados == ["Fecha y hora", "Analista"]
    assert "2026-10-01  00:00:00" in html
    assert "beto" in html
    assert not tabla.select(".celda-ubicacion")
    assert not tabla.select("[data-toggle-miniaturas-fila]")
    assert not tabla.select('a[href$="/miniatura.png"]')
    assert not tabla.select('a[href$="/mapa.png"]')
    assert f"/jobs/{job.id}/resultados/excluidos/seisan/0" not in html

    exportacion = client.get(
        f"/jobs/{job.id}/resultados/excluidos/exportar",
        query_string={"fuente": "seisan"},
    )
    assert exportacion.status_code == 200
    texto = exportacion.get_data(as_text=True)
    assert "Fecha_Hora,Analista" in texto
    assert "ID_fuente" not in texto
    assert "beto" in texto


def test_repetidos_agrupa_opciones(client, login):
    job = _job_repetidos(login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/repetidos",
        query_string={"clave": "publica_amplio"},
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Publicados: Amplio" in html
    assert "SeisComp" in html
    assert "Seisan" in html
    assert "Excluidos" in html
    assert "dropdown-menu" in html
    assert "clave=publica_estricto" in html


def test_volver_de_tabla_lleva_al_trabajo(client, login):
    job = _job_con_tabla(login)

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    boton = re.search(r'<a class="btn[^"]*" href="([^"]+)">Volver al trabajo</a>', html)
    assert boton
    assert boton.group(1) == f"/jobs/{job.id}"


def test_overview_redirige_al_trabajo(client, login):
    job = _job_con_tabla(login)

    respuesta = client.get(f"/jobs/{job.id}/resultados")

    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith(f"/jobs/{job.id}#resultados")


def test_detalle_fila_ofrece_volver_al_trabajo(client, login):
    job = _job_con_tabla(login)

    html = client.get(f"/jobs/{job.id}/resultados/no_publicados/seisan/0").get_data(as_text=True)

    assert "Volver al trabajo" in html
    assert "Volver a la tabla" in html
    assert f'href="/jobs/{job.id}"' in html


def test_detalle_trabajo_muestra_catalogos(client, login):
    job = _job_con_tabla(login)

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert 'id="resultados"' in html
    assert 'href="#resultados"' in html
    assert "Catálogos procesados" in html
    assert f'href="/jobs/{job.id}/resultados"' not in html


def test_descargas_muestra_catalogos(client, login):
    job = _job_con_tabla(login)

    html = client.get(f"/jobs/{job.id}/descargas").get_data(as_text=True)

    assert "Catálogos procesados" in html
    assert "4</strong> eventos" in html


def test_catalogo_eventquery_muestra_analista_probable(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    datos_dir = workspace / "datos"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-10-03 15:53:56,-29.519,-72.594,30.0,2.8,ML,Coquimbo,S\n",
        encoding="utf-8",
    )
    (datos_dir / "atribucion_seisan.csv").write_text(
        "fecha_eventquery,lat_eventquery,lon_eventquery,analista,dt_seg,fuente\n"
        "2026-10-03 15:53:56,-29.519,-72.594,beto,0.0,seisan\n",
        encoding="utf-8",
    )
    (datos_dir / "atribucion_seiscomp.csv").write_text(
        "fecha_eventquery,lat_eventquery,lon_eventquery,analista,dt_seg,fuente\n"
        "2026-10-03 15:53:56,-29.519,-72.594,cris,0.0,seiscomp\n",
        encoding="utf-8",
    )
    ruta_indice = workspace / "resultados" / "indice.json"
    indice = json.loads(ruta_indice.read_text(encoding="utf-8"))
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/new_2_eventquery.csv",
        "filas": 1,
    }
    ruta_indice.write_text(json.dumps(indice), encoding="utf-8")

    html = client.get(
        f"/jobs/{job.id}/catalogos?catalogo=eventquery"
    ).get_data(as_text=True)
    assert "Analista probable" in html
    assert "SeisComp: cris" in html
    assert "Seisan: beto" in html

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    ).get_data(as_text=True)
    assert "Analista probable" in detalle
    assert "SeisComp: cris; Seisan: beto" in detalle
    assert "Wadati del respaldo local" in detalle
    assert "Sin contraparte local con fases" in detalle


def test_catalogo_eventquery_muestra_wadati_del_respaldo(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    datos_dir = workspace / "datos"
    datos_dir.mkdir(parents=True, exist_ok=True)
    (datos_dir / "new_2_eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia,Percep.\n"
        "0,2026-11-06 07:23:35,-28.359,-71.875,46.5,3.6,MLv,Coquimbo,N\n",
        encoding="utf-8",
    )
    base = datetime(2026, 11, 6, 7, 23, 35)
    evento = {
        "source_id": "seiscomp",
        "event_id": "seiscomp:000584",
        "event_time": "2026-11-06 07:23:35",
        "latitude": -28.359,
        "longitude": -71.875,
        "depth_km": 46.5,
        "magnitude": 3.6,
        "magnitude_type": "MLv",
        "analyst": "maca",
        "raw_index": 0,
        "raw": {},
    }
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"), [evento]
    )
    arribos = []
    for indice, (tp, ts) in enumerate(
        [(5.0, 8.75), (10.0, 17.5), (15.0, 26.25), (20.0, 35.0)],
        start=1,
    ):
        estacion = f"E{indice}"
        for fase, segundos in (("P", tp), ("S", ts)):
            arribos.append(
                {
                    "source_id": "seiscomp",
                    "event_id": "seiscomp:000584",
                    "network": "C1",
                    "station": estacion,
                    "phase": fase,
                    "pick_time": (base + timedelta(seconds=segundos)).isoformat(
                        sep=" "
                    ),
                    "residual": 0.0,
                    "weight": 1.0,
                    "is_used_in_solution": True,
                    "station_latitude": -28.0 - indice * 0.1,
                    "station_longitude": -71.8,
                    "azimuth": indice * 45.0,
                    "distance_km": 10.0 * indice,
                    "raw": {},
                }
            )
    canonical.escribir_registros(
        canonical.ruta_arribos(workspace, "seiscomp"), arribos
    )
    destino_picks = picks_coverage.ruta(workspace, "seiscomp")
    destino_picks.parent.mkdir(parents=True, exist_ok=True)
    with destino_picks.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(
            archivo,
            fieldnames=picks_coverage.CAMPOS,
            restval="",
        )
        escritor.writeheader()
        escritor.writerow(
            {
                "fuente": "seiscomp",
                "evento": "seiscomp:000584",
                "total_n": 1,
                "senal_estado": "pendiente",
                "detalle": "[]",
            }
        )
    (datos_dir / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "fecha_local,lat_local,lon_local,analista,dt_seg,dist_km,fuente\n"
        "0,2026-11-06 07:23:35,-28.359,-71.875,"
        "2026-11-06 07:23:35,-28.359,-71.875,maca,0.0,0.1,seiscomp\n",
        encoding="utf-8",
    )
    ruta_indice = workspace / "resultados" / "indice.json"
    indice = json.loads(ruta_indice.read_text(encoding="utf-8"))
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/new_2_eventquery.csv",
        "filas": 1,
    }
    ruta_indice.write_text(json.dumps(indice), encoding="utf-8")

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    ).get_data(as_text=True)

    assert "Wadati del respaldo local" in detalle
    assert 'id="wadati-respaldo-datos"' in detalle
    assert 'data-wadati-toggle="residuos"' in detalle
    assert 'data-wadati-toggle="tabla"' in detalle
    assert "data-wadati-residuos" in detalle
    assert "seiscomp:000584" in detalle
    assert "Ver solución local" in detalle
    assert "Eventquery no tiene formas de onda propias" in detalle
    assert "data-analizar-senal" in detalle
    assert 'data-senal-evento="seiscomp:000584"' in detalle
    assert "senal_acciones.js" in detalle


def test_detalle_muestra_mapa_interactivo(client, login):
    job = _job_con_tabla(login)

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)

    assert 'id="mapa-detalle"' in html
    assert 'data-modo="offline"' in html
    assert 'id="mapa-modo-badge"' in html
    assert 'id="mapa-aviso-texto"' in html
    assert 'id="mapa-datos"' in html
    assert "Mapa interactivo" in html
    assert "Sismo registrado" in html
    assert "plotly.min.js" in html
    assert "data-topojson-url" in html
    assert "perfil-contenedor" in html
    assert 'id="perfil-detalle"' in html
    assert "vineta.js" in html
    assert 'id="mapa-seleccion-perfil"' not in html
    assert '"clave"' in html
    assert "mapa_detalle.js" in html
    assert "regiones_mapa.js" in html
    assert 'id="detalle-evento-panel"' in html
    assert 'id="detalle-evento-contenido"' in html
    assert "data-url-regiones" in html
    assert "Seisan" in html


def test_detalle_sin_perfil_muestra_aviso(client, login, monkeypatch):
    job = _job_con_tabla(login)
    monkeypatch.setattr(
        "app.blueprints.results.perfil_desde_eventos",
        lambda *args, **kwargs: None,
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)

    assert "Perfil no disponible" in html
    assert 'id="perfil-detalle"' in html
    assert 'id="mostrar-historico"' not in html


def test_detalle_muestra_frontera_en_la_vineta(client, login, monkeypatch):
    job = _job_con_tabla(login)
    monkeypatch.setattr(
        "app.blueprints.results.texto_frontera_coords",
        lambda lat, lon: "Argentina — 12.0 km",
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)

    assert "Frontera: Argentina — 12.0 km" in html
    datos = json.loads(
        re.search(
            r'<script type="application/json" id="mapa-datos">(.*?)</script>',
            html,
            re.S,
        ).group(1)
    )
    assert datos[0]["frontera"] == "Argentina — 12.0 km"


def test_tabla_muestra_columna_frontera(client, login, monkeypatch):
    job = _job_con_tabla(login)

    def _anotar(filas, lat, lon):
        for fila in filas:
            fila["Frontera_km"] = 12.0
            fila["Frontera"] = "Argentina — 12.0 km"
        return filas

    monkeypatch.setattr("app.services.results.borders.anotar_filas", _anotar)

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    assert "Frontera más cercana" in html
    assert "Argentina — 12.0 km" in html


def test_historico_se_activa_por_query(client, login, monkeypatch):
    job = _job_con_tabla(login)
    monkeypatch.setattr(
        "app.blueprints.results.perfil_desde_eventos",
        lambda *args, **kwargs: _perfil_falso(),
    )

    sin = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)
    assert 'id="mostrar-historico"' in sin
    assert "checked" not in re.search(r'<input[^>]*id="mostrar-historico"[^>]*>', sin).group(0)
    assert 'id="historico-datos"' not in sin
    assert "data-url-historico=" in sin
    assert 'id="historico-label"' in sin
    # La casilla ya no recarga la página: el histórico se pide por JSON.
    assert "this.form.submit()" not in sin

    con = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={"mapa": "offline", "historico": "1"},
    ).get_data(as_text=True)
    casilla = re.search(r'<input[^>]*id="mostrar-historico"[^>]*>', con).group(0)
    assert "checked" in casilla
    assert 'id="historico-datos"' in con
    assert "Sismicidad histórica" in con
    assert "data-url-historico=" in con
    etiqueta = re.search(r'<div[^>]*id="historico-label"[^>]*>', con).group(0)
    assert "d-none" not in etiqueta
    historico = json.loads(
        re.search(
            r'<script type="application/json" id="historico-datos">(.*?)</script>',
            con,
            re.S,
        ).group(1)
    )
    assert "planta" not in historico
    assert "perfil" in historico


def test_detalle_marca_evento_sospechoso(client, login, monkeypatch):
    job = _job_con_tabla(login)
    monkeypatch.setattr(
        "app.blueprints.results.clasificar_eventos",
        lambda *args, **kwargs: (
            [
                {
                    "latitud": -30.0,
                    "longitud": -71.0,
                    "sospechoso": True,
                }
            ],
            None,
        ),
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)

    assert "Sospechoso (borde violeta)" in html
    datos = json.loads(
        re.search(
            r'<script type="application/json" id="mapa-datos">(.*?)</script>',
            html,
            re.S,
        ).group(1)
    )
    assert datos[0]["sospechoso"] is True


def test_repetidos_detalle_oculta_ver(client, login):
    job = _job_repetidos(login)

    html = client.get(
        f"/jobs/{job.id}/resultados/repetidos/publica_amplio/0",
        query_string={"mapa": "offline"},
    ).get_data(as_text=True)

    assert "data-href=" in html
    assert ">Ver</a>" not in html
    assert "Pase el cursor por un evento" in html
    assert "lista_mapa.js" in html
    assert "data-lista-mapa" in html
    assert "data-clave=" in html
    datos_mapa = json.loads(
        re.search(
            r'id="mapa-datos">(.*?)</script>', html, re.S
        ).group(1)
    )
    assert datos_mapa
    assert all("clave_lista" in punto for punto in datos_mapa)


def test_base_incluye_aviso_de_carga(client, login):
    job = _job_con_tabla(login)
    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados"
    ).get_data(as_text=True)
    assert 'id="cargando-pagina"' in html


def test_tabla_muestra_minimapa_de_planta(client, login, monkeypatch):
    job = _job_con_tabla(login)
    monkeypatch.setattr(
        "app.blueprints.results.mapa_fila",
        lambda lat, lon: {
            "x": 50.0,
            "y": 70.0,
            "visible": True,
            "ubicacion": "Chile",
        },
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    assert "Ubicación" in html
    assert "data-toggle-miniaturas" in html
    assert "data-miniaturas-fila" in html
    assert "data-src=" in html
    assert "mapa-chile-mini" in html
    assert "minimapa-planta" in html
    assert "region-chile" in html
    assert "stroke-dasharray" in html
    assert 'cx="50.0"' in html
    assert "text-bg-success" in html
    assert "Chile" in html


def test_exportar_respeta_filtros(client, login):
    job = _job_con_tabla(login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/exportar",
        query_string={"fuente": "seisan", "f_Mag.": ">=3"},
    )

    assert respuesta.status_code == 200
    assert respuesta.data.startswith(b"\xef\xbb\xbf")
    texto = respuesta.data.decode("utf-8-sig")
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    assert len(lineas) == 2
    assert "beto" in texto
    assert "ana" not in texto


def test_tabla_filtra_por_rango_numerico(client, login):
    job = _job_con_tabla(login)

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={
            "fuente": "seisan",
            "f_Mag.": "2..3",
        },
    ).get_data(as_text=True)

    assert "ana" in html
    assert "beto" not in html
    assert 'name="f_Mag."' in html
    assert 'value="2..3"' in html
    assert 'placeholder="Mín..Máx"' in html
    assert "Descargar filtrado (1)" in html


def test_tabla_ofrece_seleccion_y_descargas(client, login):
    job = _job_con_tabla(login)

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    assert "Descargar todo" in html
    assert "Descargar filtrado" in html
    assert "Descargar seleccionados" in html
    assert "data-seleccionar-todos" in html
    assert "seleccion-evento" in html
    assert "data-descargar-seleccionados" in html
    assert "data-url-seleccionados" in html
    assert "tabla_seleccion.js" in html


def test_exportar_todo_ignora_filtros(client, login):
    job = _job_con_tabla(login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/exportar",
        query_string={"fuente": "seisan", "f_Mag.": ">=3", "todo": "1"},
    )

    assert respuesta.status_code == 200
    texto = respuesta.data.decode("utf-8-sig")
    assert "ana" in texto
    assert "beto" in texto
    assert len([linea for linea in texto.splitlines() if linea.strip()]) == 3


def test_exportar_seleccionados(client, login):
    job = _job_con_tabla(login)

    respuesta = client.post(
        f"/jobs/{job.id}/resultados/no_publicados/exportar-seleccionados",
        query_string={"fuente": "seisan"},
        data={"filas": ["1"]},
    )

    assert respuesta.status_code == 200
    texto = respuesta.data.decode("utf-8-sig")
    assert "beto" in texto
    assert "ana" not in texto
    assert len([linea for linea in texto.splitlines() if linea.strip()]) == 2


def test_exportar_seleccionados_sin_filas_devuelve_400(client, login):
    job = _job_con_tabla(login)

    respuesta = client.post(
        f"/jobs/{job.id}/resultados/no_publicados/exportar-seleccionados",
        query_string={"fuente": "seisan"},
        data={},
    )

    assert respuesta.status_code == 400


def test_exportar_sin_datos_devuelve_404(client, login):
    login()
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no-publicados/exportar",
        query_string={"fuente": "seisan"},
    )

    assert respuesta.status_code == 404


def test_tabla_no_muestra_enlace_al_catalogo_diario(client, login):
    job = _job_con_tabla(login)

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    assert "sismologia.cl" not in html
    assert 'title="Abrir el catálogo diario de sismologia.cl"' not in html


def test_tabla_repetidos_usa_la_ficha_compacta(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    ruta = workspace / "resultados" / "repetidos_seisan_amplio.csv"
    ruta.write_text(
        "fecha_hora,latitud,longitud,prof,mag,tipomag,analista\n"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,ana\n",
        encoding="utf-8",
    )
    indice_path = workspace / "resultados" / "indice.json"
    indice = json.loads(indice_path.read_text(encoding="utf-8"))
    indice["repetidos"] = {
        "seisan_amplio": {
            "archivo": "repetidos_seisan_amplio.csv",
            "filas": 1,
        }
    }
    indice_path.write_text(json.dumps(indice), encoding="utf-8")

    html = client.get(
        f"/jobs/{job.id}/resultados/repetidos",
        query_string={"clave": "seisan_amplio"},
    ).get_data(as_text=True)

    assert "Ubicación" in html
    assert "Perfil / Planta" not in html
    assert "data-toggle-miniaturas" in html
    assert "data-src=" in html


def _catalogo_seisan(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "salida_collect.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,10.0,3.0,ML,ana\n"
        "1,2026-10-02 00:00:00,-31.0,-72.0,20.0,4.0,ML,beto\n",
        encoding="utf-8",
    )
    indice_path = workspace / "resultados" / "indice.json"
    indice = json.loads(indice_path.read_text(encoding="utf-8"))
    indice["catalogos"] = {
        "seisan": {"archivo": "datos/salida_collect.csv", "filas": 2}
    }
    indice_path.write_text(json.dumps(indice), encoding="utf-8")
    return job


def test_catalogo_lista_con_las_mismas_prestaciones(client, login):
    job = _catalogo_seisan(client, login)

    html = client.get(
        f"/jobs/{job.id}/catalogos", query_string={"catalogo": "seisan"}
    ).get_data(as_text=True)

    assert "Catálogos" in html
    assert "Seisan" in html
    assert "Ubicación" in html
    assert "Explorar catálogo" in html
    assert "Exportar tabla" in html
    assert "Filtrada (" in html
    assert "Completa" in html
    assert "data-src=" in html
    assert "2026-10-01" in html
    assert "tabla-resultados tabla-catalogos" in html
    assert "text-nowrap col-fecha" in html
    assert "btn-miniaturas-icono" in html
    assert 'aria-label="Ver miniaturas"' in html
    assert ">Ver miniaturas<" not in html


def test_catalogo_detalle_de_evento(client, login):
    job = _catalogo_seisan(client, login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/0"
    )

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Evento" in html
    assert "Fecha y hora" in html
    assert "ana" in html


def test_detalle_trabajo_muestra_menu_catalogos(client, login):
    job = _catalogo_seisan(client, login)

    html = client.get(f"/jobs/{job.id}").get_data(as_text=True)

    assert "Catálogos" in html
    assert "Paneles" in html
    assert f"/jobs/{job.id}/catalogos?catalogo=seisan" in html
    assert f"/jobs/{job.id}/paneles" in html


def test_catalogo_miniatura_y_mapa(client, login, monkeypatch):
    job = _catalogo_seisan(client, login)
    from app.blueprints import results as results_bp

    png = b"\x89PNG\r\n\x1a\n"
    monkeypatch.setattr(results_bp, "generar_miniatura", lambda *a, **k: png)
    monkeypatch.setattr(results_bp, "generar_mapa", lambda *a, **k: png)

    mini = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/0/miniatura.png"
    )
    mapa = client.get(f"/jobs/{job.id}/resultados/catalogos/seisan/0/mapa.png")

    assert mini.status_code == 200
    assert mini.data == png
    assert mapa.status_code == 200
    assert mapa.data == png


def test_catalogo_exporta_filtrado(client, login):
    job = _catalogo_seisan(client, login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/exportar",
        query_string={"catalogo": "seisan", "f_Analista": "ana"},
    )

    assert respuesta.status_code == 200
    assert respuesta.data.startswith(b"\xef\xbb\xbf")
    texto = respuesta.data.decode("utf-8-sig")
    assert "ana" in texto
    assert "beto" not in texto


def test_repetidos_vacio_explica_el_alcance(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "repetidos_publica_amplio.csv").write_text(
        "fecha_hora,latitud,longitud,prof,mag,tipomag,referencia,percibido\n",
        encoding="utf-8",
    )
    indice_path = workspace / "resultados" / "indice.json"
    indice = json.loads(indice_path.read_text(encoding="utf-8"))
    indice["repetidos"] = {
        "publica_amplio": {
            "archivo": "repetidos_publica_amplio.csv",
            "filas": 0,
        }
    }
    indice_path.write_text(json.dumps(indice), encoding="utf-8")

    html = client.get(
        f"/jobs/{job.id}/resultados/repetidos",
        query_string={"clave": "publica_amplio"},
    ).get_data(as_text=True)

    assert "Sin repetidos en el período." in html
    assert "Duplicados internos por catálogo, no entre fuentes." in html
    assert "No hay eventos con estos filtros." not in html


def _evento_eventquery(raw_index=0):
    return {
        "source_id": "eventquery",
        "event_id": f"eventquery:{raw_index:06d}",
        "source_event_id": str(raw_index),
        "event_time": "2026-10-01 00:00:00",
        "latitude": -30.0,
        "longitude": -71.0,
        "depth_km": 10.0,
        "magnitude": 2.5,
        "magnitude_type": "ML",
        "analyst": "",
        "raw_index": raw_index,
        "raw": {"Referencia": "Prueba"},
    }


def _destino(respuesta):
    from urllib.parse import parse_qs, urlparse

    partes = urlparse(respuesta.headers["Location"])
    return partes.path, parse_qs(partes.query)


def test_revisar_no_publicado_redirige_a_revision_local(client, login):
    job = _job_con_tabla(login)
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
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0/revisar"
    )

    assert respuesta.status_code == 302
    ruta, query = _destino(respuesta)
    assert ruta == f"/jobs/{job.id}/paneles/revision-local"
    assert query["fuente"] == ["seisan"]
    assert query["evento"] == ["seisan:000000"]
    assert query["volver_etiqueta"] == ["Volver a la tabla"]


def test_revisar_eventquery_desde_catalogo_redirige_a_publicacion(
    client, login
):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,Prueba\n",
        encoding="utf-8",
    )
    indice = json.loads((workspace / "resultados" / "indice.json").read_text())
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/eventquery.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(json.dumps(indice))
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [_evento_eventquery()],
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0/revisar"
    )

    assert respuesta.status_code == 302
    ruta, query = _destino(respuesta)
    assert ruta == f"/jobs/{job.id}/paneles/publicacion/0"
    assert query["volver_etiqueta"] == ["Volver a la tabla"]


def test_revisar_no_actualizado_redirige_a_publicacion(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,"
        "tipo_mag_local,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,analista,"
        "dt_seg,dlat,dlon,dist_km,publicacion_probable,revision,"
        "revision_motivo,revision_orden,discrepancias\n"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,ana,"
        "0.0,0.0,0.0,0.0,Esta fuente,Alta,,1,\n",
        encoding="utf-8",
    )
    indice = json.loads((workspace / "resultados" / "indice.json").read_text())
    indice["no_actualizados"]["seisan"] = {
        "archivo": "no_actualizados_seisan.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(json.dumps(indice))
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [_evento_eventquery()],
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_actualizados/seisan/0/revisar"
    )

    assert respuesta.status_code == 302
    ruta, _query = _destino(respuesta)
    assert ruta == f"/jobs/{job.id}/paneles/publicacion/0"


def test_revisar_repetido_publicado_redirige_a_publicacion(client, login):
    job = _job_repetidos(login)
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [_evento_eventquery()],
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/repetidos/publica_amplio/0/revisar"
    )

    assert respuesta.status_code == 302
    ruta, _query = _destino(respuesta)
    assert ruta == f"/jobs/{job.id}/paneles/publicacion/0"


def test_revisar_sin_evento_resoluble_vuelve_a_la_tabla(client, login):
    job = _job_con_tabla(login)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0/revisar",
        follow_redirects=True,
    )

    assert respuesta.status_code == 200
    assert "No se pudo determinar el evento que se revisará" in (
        respuesta.get_data(as_text=True)
    )


def test_detalle_eventquery_sin_indicios_ofrece_revision(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,Prueba\n",
        encoding="utf-8",
    )
    indice = json.loads((workspace / "resultados" / "indice.json").read_text())
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/eventquery.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(json.dumps(indice))
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [_evento_eventquery()],
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    ).get_data(as_text=True)

    assert "Solicitar revisión" in html
    assert (
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0/revisar" in html
    )


def test_revisar_no_actualizado_sin_publicado_usa_revision_local(
    client, login
):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,"
        "tipo_mag_local,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,analista,"
        "dt_seg,dlat,dlon,dist_km,publicacion_probable,revision,"
        "revision_motivo,revision_orden,discrepancias\n"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,ana,"
        "0.0,0.0,0.0,0.0,Esta fuente,Alta,,1,\n",
        encoding="utf-8",
    )
    indice = json.loads((workspace / "resultados" / "indice.json").read_text())
    indice["no_actualizados"]["seisan"] = {
        "archivo": "no_actualizados_seisan.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(json.dumps(indice))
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
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/no_actualizados/seisan/0/revisar"
    )

    assert respuesta.status_code == 302
    ruta, query = _destino(respuesta)
    assert ruta == f"/jobs/{job.id}/paneles/revision-local"
    assert query["fuente"] == ["seisan"]
    assert query["evento"] == ["seisan:000000"]


def test_detalle_eventquery_muestra_revision_existente(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia\n"
        "0,2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,Prueba\n",
        encoding="utf-8",
    )
    indice = json.loads((workspace / "resultados" / "indice.json").read_text())
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/eventquery.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(json.dumps(indice))
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [_evento_eventquery()],
    )
    admin = User.query.filter_by(username="tester").one()
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id="eventquery",
        created_by_id=admin.id,
        assigned_to_id=admin.id,
        status="notificada",
        notified_at=utcnow(),
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id="eventquery",
            event_id="eventquery:000000",
            source_event_id="0",
            fila_catalogo=0,
            event_time="2026-10-01 00:00:00",
        )
    )
    db.session.commit()

    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    ).get_data(as_text=True)

    assert "Este evento está en una solicitud de revisión" in html
    assert "Ver solicitud" in html
    assert "Solicitar revisión" not in html


def test_detalle_oculta_volver_al_trabajo_si_el_retorno_es_el_trabajo(
    client, login
):
    job = _job_con_tabla(login)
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
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
                "analyst": "ana",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={
            "volver": f"/jobs/{job.id}#sin-cruce-detalle",
            "volver_etiqueta": "Volver a Sin cruce",
        },
    ).get_data(as_text=True)

    assert ">Volver a Sin cruce</a>" in html
    assert ">Volver al trabajo</a>" not in html

    html = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0",
        query_string={
            "volver": f"/jobs/{job.id}/resultados/no-publicados?fuente=seisan",
            "volver_etiqueta": "Volver a la tabla",
        },
    ).get_data(as_text=True)

    assert ">Volver al trabajo</a>" in html
    assert ">Volver a la tabla</a>" in html


def test_tabla_no_actualizados_muestra_prioridad_y_solicitud(
    client, login
):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "resultados" / "no_actualizados_seisan.csv").write_text(
        "fecha_local,lat_local,lon_local,prof_local,mag_local,"
        "tipo_mag_local,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,analista,"
        "dt_seg,dlat,dlon,dist_km,publicacion_probable,revision,"
        "revision_motivo,revision_orden,discrepancias\n"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,ana,"
        "0,0,0,0,Esta fuente,Alta,,1,\n",
        encoding="utf-8",
    )
    indice_path = workspace / "resultados" / "indice.json"
    indice = json.loads(indice_path.read_text(encoding="utf-8"))
    indice["no_actualizados"] = {
        "seisan": {
            "archivo": "no_actualizados_seisan.csv",
            "filas": 1,
        }
    }
    indice_path.write_text(json.dumps(indice), encoding="utf-8")

    html = client.get(
        f"/jobs/{job.id}/resultados/no-actualizados?fuente=seisan"
    ).get_data(as_text=True)

    sopa = BeautifulSoup(html, "html.parser")
    encabezados = [
        th.get_text(" ", strip=True) for th in sopa.select("thead th")
    ]
    assert "Prioridad" in encabezados
    assert "Revisión" not in encabezados
    assert "Solicitud" in encabezados
    assert "Alta" in html
    assert sopa.select_one(".table-responsive.tabla-listado-scroll") is not None

def test_catalogo_eventquery_destaca_atribucion_preferente(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia\n"
        "0,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,Prueba\n",
        encoding="utf-8",
    )
    indice = json.loads(
        (workspace / "resultados" / "indice.json").read_text()
    )
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/eventquery.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(indice)
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000001",
                "source_event_id": "",
                "event_time": "2026-12-01 04:31:19",
                "latitude": -30.47,
                "longitude": -69.32,
                "depth_km": 6.1,
                "magnitude": 3.6,
                "magnitude_type": "MLv",
                "analyst": "",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "0,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,N,"
        "2026-12-01 04:31:19,-30.467,-69.316,6.1,3.6,MLv,"
        "eatl,0.0,0.003,0.004,0.508,2,seiscomp\n"
        "0,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,N,"
        "2026-12-01 04:31:21,-30.344,-69.396,153.7,4.0,MLv,"
        "Jere,2.0,0.126,0.076,15.793,2,seiscomp\n",
        encoding="utf-8",
    )

    html = client.get(
        f"/jobs/{job.id}/catalogos",
        query_string={"catalogo": "eventquery"},
    ).get_data(as_text=True)
    assert "Preferente" in html
    assert "eatl" in html
    assert "Jere" in html
    assert "2026-12-01 04:31:19" in html

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    )
    assert detalle.status_code == 200
    detalle_html = detalle.get_data(as_text=True)
    assert "Atribución del evento publicado" in detalle_html
    assert "Solución preferente" in detalle_html
    assert "También cruza" in detalle_html
    assert "eatl" in detalle_html
    assert "Jere" in detalle_html


def test_catalogo_eventquery_sin_alternativas_no_muestra_preferente(
    client, login
):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    (workspace / "datos").mkdir(parents=True, exist_ok=True)
    (workspace / "datos" / "eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia\n"
        "0,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,Prueba\n",
        encoding="utf-8",
    )
    indice = json.loads(
        (workspace / "resultados" / "indice.json").read_text()
    )
    indice["catalogos"]["eventquery"] = {
        "archivo": "datos/eventquery.csv",
        "filas": 1,
    }
    (workspace / "resultados" / "indice.json").write_text(
        json.dumps(indice)
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000001",
                "source_event_id": "",
                "event_time": "2026-12-01 04:31:19",
                "latitude": -30.47,
                "longitude": -69.32,
                "depth_km": 6.1,
                "magnitude": 3.6,
                "magnitude_type": "MLv",
                "analyst": "",
                "raw_index": 0,
                "raw": {},
            }
        ],
    )
    (workspace / "datos" / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "0,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,N,"
        "2026-12-01 04:31:19,-30.467,-69.316,6.1,3.6,MLv,"
        "eatl,0.0,0.003,0.004,0.508,1,seiscomp\n",
        encoding="utf-8",
    )

    html = client.get(
        f"/jobs/{job.id}/catalogos",
        query_string={"catalogo": "eventquery"},
    ).get_data(as_text=True)
    assert "Solución local única" in html
    assert "Preferente</span>" not in html

    detalle = client.get(
        f"/jobs/{job.id}/resultados/catalogos/eventquery/0"
    )
    assert detalle.status_code == 200
    detalle_html = detalle.get_data(as_text=True)
    assert "Única solución local" in detalle_html
    assert "Solo hay una solución local que cruza" in detalle_html
    assert "Solución preferente" not in detalle_html


def test_tabla_resultados_muestra_solicitud_de_otro_trabajo(client, login):
    job = _job_con_tabla(login)
    workspace = ruta_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seisan"),
        [
            {
                "source_id": "seisan",
                "event_id": "seisan:000000",
                "source_event_id": "stable-1",
                "raw_index": 0,
                "event_time": "2026-10-01 00:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 10.0,
                "magnitude": 2.5,
                "magnitude_type": "ML",
            }
        ],
    )
    admin = User.query.filter_by(username="tester").first()
    job_anterior = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 9, 1, tzinfo=UTC),
        period_end=datetime(2026, 9, 30, tzinfo=UTC),
        status="done",
    )
    db.session.add(job_anterior)
    db.session.commit()
    solicitud = ReviewRequest(
        job_id=job_anterior.id,
        source_id="seisan",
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
            source_id="seisan",
            event_id="seisan:000000",
            source_event_id="stable-1",
            fila_catalogo=0,
            event_time="2026-10-01 00:00:00",
            latitude=-30.0,
            longitude=-71.0,
            depth_km=10.0,
            magnitude=2.5,
        )
    )
    db.session.commit()

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados?fuente=seisan"
    ).get_data(as_text=True)

    assert "Notificada" in html
    assert f"Trabajo {job_anterior.id[:8]}" in html
