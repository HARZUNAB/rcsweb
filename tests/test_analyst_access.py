"""Acceso por analista en Resultados, Catálogos y descargas."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from app.extensions import db
from app.models import Job, User, nuevo_uuid
from app.services.workspace import crear_workspace


def _usuario(username, code, role="analista"):
    usuario = User(
        username=username,
        role=role,
        analyst_code=code,
        active=True,
    )
    usuario.set_password("secret")
    db.session.add(usuario)
    db.session.commit()
    return usuario


def _job(creador_id):
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status="done",
        created_by_id=creador_id,
    )
    db.session.add(job)
    db.session.commit()
    return job


def _preparar(app, usuario):
    job = _job(usuario.id)
    workspace = crear_workspace(job.id)
    resultados = workspace / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)
    cabecera = (
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista,"
        "Publicado_en,Estado,Dt_otra_seg,Dist_otra_km,Analista_otra\n"
    )
    filas = (
        "0,2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,ana,,Sin coincidencia,,,\n"
        "1,2026-10-02 00:00:00,-31.0,-72.0,20.0,3.5,ML,beto,,Sin coincidencia,,,\n"
    )
    (resultados / "no_publicados_seisan.csv").write_text(
        cabecera + filas, encoding="utf-8"
    )
    (resultados / "catalogo_seisan.csv").write_text(
        "Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista,Referencia\n"
        "2026-10-01 00:00:00,-30.0,-71.0,10.0,2.5,ML,ana,Coquimbo\n"
        "2026-10-02 00:00:00,-31.0,-72.0,20.0,3.5,ML,beto,Valparaíso\n",
        encoding="utf-8",
    )
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {
                    "seisan": {
                        "archivo": "no_publicados_seisan.csv",
                        "filas": 2,
                    }
                },
                "no_actualizados": {},
                "repetidos": {},
                "catalogos": {
                    "seisan": {
                        "archivo": "resultados/catalogo_seisan.csv",
                        "filas": 2,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return job


def _login(client, username):
    client.post("/logout")
    return client.post(
        "/login", data={"username": username, "password": "secret"}
    )


def test_analista_solo_ve_sus_filas_en_resultados(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "ana")

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    assert "ana" in html
    assert "beto" not in html
    assert "Mostrando 1–1 de 1" in html


def test_admin_ve_todas_las_filas_de_resultados(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "tester")

    html = client.get(
        f"/jobs/{job.id}/resultados/no-publicados",
        query_string={"fuente": "seisan"},
    ).get_data(as_text=True)

    assert "ana" in html
    assert "beto" in html


def test_analista_no_abre_detalle_ajeno(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "ana")

    propio = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/0"
    )
    ajeno = client.get(
        f"/jobs/{job.id}/resultados/no_publicados/seisan/1"
    )

    assert propio.status_code == 200
    assert ajeno.status_code == 403


def test_catalogos_analista_global_sin_columnas_de_analista(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "ana")

    html = client.get(
        f"/jobs/{job.id}/catalogos",
        query_string={"catalogo": "seisan"},
    ).get_data(as_text=True)

    assert "Coquimbo" in html
    assert "Valparaíso" in html
    assert 'name="f_Analista"' not in html
    assert "Explorar catálogo" in html
    assert "Exportar tabla" not in html
    assert "Descargar todo" not in html
    assert "Descargar filtrado" not in html
    assert "Descargar seleccionados" not in html
    assert 'title="Abrir el catálogo diario de sismologia.cl"' not in html
    assert ">Ver</a>" not in html
    assert "Ver miniaturas" not in html


def test_catalogos_admin_mantiene_columnas_y_botones(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "tester")

    html = client.get(
        f"/jobs/{job.id}/catalogos",
        query_string={"catalogo": "seisan"},
    ).get_data(as_text=True)

    assert 'name="f_Analista"' in html
    assert "Explorar catálogo" in html
    assert "Exportar tabla" in html
    assert "Filtrada (" in html
    assert "Completa" in html
    assert "Descargar todo" not in html
    assert "Descargar filtrado" not in html
    assert "Descargar seleccionados" in html
    assert 'title="Abrir el catálogo diario de sismologia.cl"' not in html
    assert "Ver miniaturas" in html


def test_catalogo_nuevo_csv_sanitizado_y_sin_analista(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "ana")

    preview = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"
    )
    assert preview.status_code == 200
    html = preview.get_data(as_text=True)
    assert "Descargar CSV" in html
    assert "Descargar ZIP" in html
    assert "v=catalogo-" in html

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo.csv"
    )
    assert respuesta.status_code == 200
    texto = respuesta.get_data(as_text=True)
    assert "Fecha y hora,Latitud,Longitud,Prof. (km),Mag.,Tipo mag.,Referencia geográfica" in texto
    assert "ana" not in texto
    assert "beto" not in texto
    assert "Coquimbo" in texto
    assert "Valparaíso" in texto


def test_catalogos_descarga_catalogo_sin_exportar(app, client):
    catalogos = _usuario("catalogos", "cat", role="catalogos")
    _usuario("beto", "beto")
    job = _preparar(app, catalogos)
    _login(client, "catalogos")

    html = client.get(
        f"/jobs/{job.id}/catalogos",
        query_string={"catalogo": "seisan"},
    ).get_data(as_text=True)

    assert "Explorar catálogo" in html
    assert "Exportar tabla" not in html
    assert "Descargar todo" not in html
    assert "Descargar filtrado" not in html
    assert "Descargar seleccionados" not in html
    assert client.get(
        f"/jobs/{job.id}/resultados/catalogos/exportar",
        query_string={"catalogo": "seisan", "todo": "1"},
    ).status_code == 403


def test_catalogo_ver_csv_respeta_filtros(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "tester")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/ver/csv"

    respuesta = client.get(url, query_string={"f_Analista": "beto"})

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Vista previa" in html
    assert "Solo lectura" in html
    assert "no se puede editar" in html
    assert "Mostrando 1 fila." in html
    assert "Fecha y hora" in html
    assert "Valparaíso" in html
    assert "Coquimbo" not in html
    assert "Descargar" in html
    assert "Volver" in html


def test_catalogo_ver_csv_embed(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/ver/csv"

    respuesta = client.get(url, query_string={"embed": "1"})

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Vista previa · solo lectura" in html
    assert "Descargar" in html
    assert "<nav" not in html
    assert "navbar" not in html


def test_catalogo_ver_txt_respeta_filtros(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "tester")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/ver/txt"

    respuesta = client.get(url, query_string={"f_Analista": "beto"})

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Mostrando 1 línea." in html
    assert "tabulaciones" in html
    assert "Valparaíso" in html
    assert "Coquimbo" not in html
    assert "\t" in html


def test_catalogo_ver_zip_lista_contenido(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    datos = {
        "total": 1,
        "campos": ["Fecha y hora"],
        "filas": [{"Fecha y hora": "2026-10-01 00:00:00"}],
        "txt": "2026-10-01 00:00:00\t--\t--\t--\t--\t--\t--\t--\n",
        "eventos": [{"perfil": "P001"}],
        "perfiles": ["P001"],
        "perfiles_total": {"P001": 1},
        "plantas": [
            {
                "clave": "nacional",
                "titulo": "Chile continental",
                "territorio": "Nacional",
                "eventos": [{}],
                "total": 1,
                "vista_local": True,
            }
        ],
    }
    extra = {
        "cache_key": "clave",
        "resumen": {},
        "filtros_texto": "Sin filtros",
    }
    monkeypatch.setattr(
        "app.blueprints.results._datos_catalogo",
        lambda *_args, **_kwargs: ("archivo.csv", "Seisan", datos, extra),
    )
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/ver/zip"

    html = client.get(
        url,
        query_string={"plantas": "1", "perfiles": "ambos", "zoom": "0.5"},
    ).get_data(as_text=True)
    assert "Zoom de mapas: 50 %" in html
    assert "zoom=0.5" in html
    assert "catalogo.csv" in html
    assert "catalogo.txt" in html
    assert "LEEME.txt" in html
    assert "planta_nacional.png" in html
    assert "planta_nacional_local.png" in html
    assert "perfil_P001.png" in html
    assert "perfil_P001_planta.png" in html
    assert "Se genera al descargar" in html

    html = client.get(
        url, query_string={"plantas": "0", "perfiles": "solo"}
    ).get_data(as_text=True)
    assert "planta_nacional.png" not in html
    assert "planta_nacional_local.png" not in html
    assert "perfil_P001.png" in html
    assert "perfil_P001_planta.png" not in html


def test_catalogo_txt_descarga_filtrada(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "tester")

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo.txt",
        query_string={"f_Analista": "beto"},
    )

    assert respuesta.status_code == 200
    assert respuesta.mimetype == "text/plain"
    texto = respuesta.data.decode("utf-8")
    assert "\t" in texto
    assert "Valparaíso" in texto
    assert "Coquimbo" not in texto
    assert respuesta.headers["Content-Disposition"].startswith("attachment;")


def test_catalogo_zip_incluye_csv_y_mapa(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "ana")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    monkeypatch.setattr(
        "app.services.catalog_export.mapa_planta",
        lambda *args, **kwargs: png,
    )
    monkeypatch.setattr(
        "app.services.catalog_export.mapa_perfil",
        lambda *args, **kwargs: None,
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo.zip"
    )

    assert respuesta.status_code == 200
    assert respuesta.mimetype == "application/zip"
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(respuesta.data)) as archivo:
        assert "catalogo.csv" in archivo.namelist()
        assert "catalogo.txt" in archivo.namelist()
        assert "LEEME.txt" in archivo.namelist()
        assert "planta_nacional.png" in archivo.namelist()
        csv = archivo.read("catalogo.csv").decode("utf-8-sig")
        assert "ana" not in csv
        assert "beto" not in csv
        leeme = archivo.read("LEEME.txt").decode("utf-8")
        assert "-- significa dato no disponible" in leeme
        assert "localidad más cercana" in leeme


def test_analista_sin_codigo_no_accede_a_catalogos(app, client):
    ana = _usuario("sin-codigo", None)
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "sin-codigo")

    respuesta = client.get(
        f"/jobs/{job.id}/catalogos",
        query_string={"catalogo": "seisan"},
    )

    assert respuesta.status_code == 403


def test_catalogo_analista_accede_a_su_detalle_pero_no_al_ajeno(
    app, client
):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)
    _login(client, "ana")

    assert client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/0"
    ).status_code == 200
    assert client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/1"
    ).status_code == 403
    assert client.get(
        f"/jobs/{job.id}/resultados/catalogos/exportar",
        query_string={"catalogo": "seisan", "todo": "1"},
    ).status_code == 403


def test_catalogo_no_genera_mapas_al_cargar_la_pagina(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")

    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"
    ).get_data(as_text=True)

    assert 'src="/jobs' not in html
    assert "js-mapa-ver" in html
    assert "js-mapa-descargar" in html
    assert "catalogo_mapas.js" in html
    assert "catalogo-actividad" in html
    assert 'id="mapas-sin-leyenda"' in html
    assert "Sin leyenda" in html
    assert 'id="mapas-zoom"' in html
    assert "rcs-panel-opciones" in html
    assert "rcs-panel-resumen" in html
    assert "rcs-toolbar-mapas" in html
    assert "rcs-acciones-mapa" in html
    assert "Descargas de datos" in html
    assert "El ZIP con mapas se genera en" in html
    assert html.count("Descargar ZIP") == 1
    assert html.count("Ver contenido") == 1
    assert 'id="modalArchivoCatalogo"' in html
    assert "js-ver-archivo" in html
    assert 'target="_blank"' not in html
    assert 'id="mapa-zoom-menos"' in html
    assert 'id="mapa-zoom-mas"' in html
    assert 'id="mapa-zoom-restablecer"' in html
    assert "Descargar TXT" in html
    assert "catalogo.txt" in html
    assert "LEEME.txt" in html
    assert "/ver/csv" in html
    assert "/ver/txt" in html
    assert "/ver/zip" in html
    assert "Ver contenido" in html
    assert "planta_nacional_local.png" in html
    assert 'data-vista-local="1"' in html


def test_catalogo_muestra_panel_de_filtros(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")

    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"
    ).get_data(as_text=True)

    assert "Cuadrante geográfico" in html
    assert 'name="f_Latitud_min"' in html
    assert 'name="f_Latitud_max"' in html
    assert 'name="f_Longitud_min"' in html
    assert 'name="f_Longitud_max"' in html
    assert 'name="f_Fecha_Hora_min"' in html
    assert 'name="f_Fecha_Hora_max"' in html
    assert 'placeholder="AAAA-MM-DD HH:MM:SS"' in html
    assert 'pattern="\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}"' in html
    assert "data-fecha-filtro" in html
    assert "catalogo_filtros.js" in html
    assert 'name="f_Prof._min"' in html
    assert 'name="f_Mag._max"' in html
    assert "Tipo mag." in html
    assert "Referencia geográfica" in html
    assert "Aplicar filtros" in html
    assert "Limpiar filtros" in html
    assert 'name="aplicado" value="1"' in html
    assert "limpiado=1" in html


def test_catalogo_notifica_filtros_aplicados(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"

    html = client.get(
        url,
        query_string={
            "aplicado": "1",
            "f_Latitud_min": "-30.5",
            "f_Latitud_max": "-29.5",
            "f_Longitud_min": "-71.5",
            "f_Longitud_max": "-70.5",
        },
    ).get_data(as_text=True)
    assert "Se aplicaron los filtros. 1 evento coincide." in html

    html = client.get(
        url, query_string={"aplicado": "1", "f_Latitud_min": "10"}
    ).get_data(as_text=True)
    assert "Se aplicaron los filtros. 0 eventos coinciden." in html

    html = client.get(
        url, query_string={"limpiado": "1"}
    ).get_data(as_text=True)
    assert "Se limpiaron los filtros." in html

    html = client.get(
        url, query_string={"f_Latitud_min": "-30.5"}
    ).get_data(as_text=True)
    assert "Se aplicaron los filtros." not in html


def test_catalogo_perfiles_como_tabla(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    datos = {
        "total": 1,
        "plantas": [],
        "perfiles": ["P001"],
        "perfiles_total": {"P001": 1},
        "columnas_filtro": [],
        "opciones_analista": [],
        "opciones_tipo_mag": [],
        "txt": "",
        "filas": [],
        "campos": [],
    }
    extra = {
        "cache_key": "clave",
        "resumen": {},
        "filtros_texto": "Sin filtros",
    }
    monkeypatch.setattr(
        "app.blueprints.results._datos_catalogo",
        lambda *_args, **_kwargs: ("archivo.csv", "Seisan", datos, extra),
    )

    html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"
    ).get_data(as_text=True)

    assert "<th>Perfil</th>" in html
    assert "<th>Eventos</th>" in html
    assert "<th>Ver</th>" in html
    assert "<th>Descargar</th>" in html
    assert "P001" in html
    assert "Planta/perfil" in html


def test_catalogo_filtros_analista_y_tipo_por_defecto(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "tester")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"

    html = client.get(url).get_data(as_text=True)
    assert 'name="f_Analista"' in html
    assert 'name="f_Tipo_mag."' in html
    assert html.count('<option value="">Todos</option>') >= 2
    assert 'value="ana"' in html
    assert 'value="beto"' in html
    assert 'value="ML"' in html
    assert "2 eventos" in html

    filtrado = client.get(
        url, query_string={"f_Analista": "beto"}
    ).get_data(as_text=True)
    assert "1 evento" in filtrado
    assert 'value="ana"' in filtrado
    assert 'value="beto"' in filtrado


def test_catalogo_filtra_por_cuadrante_y_fecha(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"

    html = client.get(
        url,
        query_string={
            "f_Latitud_min": "-30.5",
            "f_Latitud_max": "-29.5",
            "f_Longitud_min": "-71.5",
            "f_Longitud_max": "-70.5",
        },
    ).get_data(as_text=True)
    assert "1 evento" in html
    assert "Latitud -30.5 a -29.5" in html

    html = client.get(
        url, query_string={"f_Fecha_Hora_min": "2026-10-02T00:00:00"}
    ).get_data(as_text=True)
    assert "1 evento" in html
    assert (
        "Fecha y hora 2026-10-02 00:00:00 a 2026-10-31 23:59:59"
        in html
    )
    assert 'value="2026-10-02 00:00:00"' in html
    assert 'value="2026-10-31 23:59:59"' in html

    html = client.get(
        url, query_string={"f_Fecha_Hora_max": "2026-10-01"}
    ).get_data(as_text=True)
    assert "1 evento" in html
    assert 'value="2026-10-01 00:00:00"' in html
    assert 'value="2026-10-01 23:59:59"' in html


def test_catalogo_fechas_por_defecto_del_trabajo(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"

    html = client.get(url).get_data(as_text=True)

    assert 'data-fecha-min="2026-10-01 00:00:00"' in html
    assert 'data-fecha-max="2026-10-31 23:59:59"' in html
    assert 'value="2026-10-01 00:00:00"' in html
    assert 'value="2026-10-31 23:59:59"' in html


def test_catalogo_acota_fechas_al_periodo_del_trabajo(app, client):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    url = f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"

    html = client.get(
        url, query_string={"f_Fecha_Hora_min": "2020-01-01T00:00:00"}
    ).get_data(as_text=True)
    assert "2 eventos" in html
    assert 'value="2026-10-01 00:00:00"' in html
    assert 'value="2020-01-01' not in html

    html = client.get(
        url, query_string={"f_Fecha_Hora_max": "2030-01-01T00:00:00"}
    ).get_data(as_text=True)
    assert "2 eventos" in html
    assert 'value="2026-10-31 23:59:59"' in html
    assert 'value="2030-01-01' not in html

    html = client.get(
        url, query_string={"f_Fecha_Hora_min": "2027-01-01T00:00:00"}
    ).get_data(as_text=True)
    assert "0 eventos" in html

    csv = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo.csv",
        query_string={
            "f_Latitud_min": "-30.5",
            "f_Latitud_max": "-29.5",
            "f_Longitud_min": "-71.5",
            "f_Longitud_max": "-70.5",
        },
    )
    texto = csv.data.decode("utf-8-sig")
    assert "Coquimbo" in texto
    assert "Valparaíso" not in texto


def test_catalogo_zip_respeta_opciones(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    datos = {
        "total": 2,
        "campos": ["Fecha y hora"],
        "filas": [{"Fecha y hora": "2026-10-01 00:00:00"}],
        "eventos": [{"perfil": "P001"}],
        "perfiles": ["P001"],
        "perfiles_total": {"P001": 1},
        "plantas": [
            {
                "clave": "nacional",
                "titulo": "Chile continental",
                "territorio": "Nacional",
                "eventos": [{}],
                "total": 1,
                "vista_local": True,
            }
        ],
    }
    extra = {
        "cache_key": "clave",
        "resumen": {},
        "filtros_texto": "Sin filtros",
    }
    monkeypatch.setattr(
        "app.blueprints.results._datos_catalogo",
        lambda *_args, **_kwargs: ("archivo.csv", "Seisan", datos, extra),
    )
    monkeypatch.setattr(
        "app.services.catalog_export.mapa_planta",
        lambda *args, **kwargs: png,
    )
    monkeypatch.setattr(
        "app.services.catalog_export.mapa_perfil",
        lambda *args, **kwargs: png,
    )

    import io
    import zipfile

    def nombres(query):
        respuesta = client.get(
            f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo.zip",
            query_string=query,
        )
        assert respuesta.status_code == 200
        with zipfile.ZipFile(io.BytesIO(respuesta.data)) as archivo:
            return set(archivo.namelist())

    base = {"catalogo.csv", "catalogo.txt", "LEEME.txt"}
    assert nombres({"plantas": "0", "perfiles": "solo"}) == base | {
        "perfil_P001.png",
    }
    assert nombres({"plantas": "1", "perfiles": "con_planta"}) == base | {
        "planta_nacional.png",
        "planta_nacional_local.png",
        "perfil_P001_planta.png",
    }
    assert nombres({"plantas": "1", "perfiles": "ambos"}) == base | {
        "planta_nacional.png",
        "planta_nacional_local.png",
        "perfil_P001.png",
        "perfil_P001_planta.png",
    }


def test_catalogo_mapa_muestra_filtros_aplicados(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    from app.services import catalog_export
    from app.services.workspace import ruta_workspace

    datos = catalog_export.preparar_catalogo(
        ruta_workspace(job.id),
        "resultados/catalogo_seisan.csv",
        "seisan",
        q="Valparaiso",
        filtros={"Mag.": ">=3"},
    )
    clave = datos["plantas"][0]["clave"]
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    capturado = {}

    def falso(*args, **kwargs):
        capturado.update(kwargs)
        return png

    monkeypatch.setattr(
        "app.services.catalog_export.mapa_planta", falso
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo/planta/{clave}.png",
        query_string={"f_Mag.": ">=3", "q": "Valparaiso"},
    )

    assert respuesta.status_code == 200
    subtitulo = " ".join(capturado["resumen"]["subtitulo"])
    assert "Filtros aplicados" in subtitulo
    assert "Mag. >= 3" in subtitulo
    assert "Valparaiso" in subtitulo


def test_catalogo_mapa_sin_leyenda_pasa_la_opcion(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    from app.services import catalog_export
    from app.services.workspace import ruta_workspace

    datos = catalog_export.preparar_catalogo(
        ruta_workspace(job.id),
        "resultados/catalogo_seisan.csv",
        "seisan",
    )
    clave = datos["plantas"][0]["clave"]
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    capturado = {}

    def falso(*args, **kwargs):
        capturado.update(kwargs)
        return png

    monkeypatch.setattr("app.services.catalog_export.mapa_planta", falso)

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo/planta/{clave}.png",
        query_string={"sin_leyenda": "1", "zoom": "0.5", "vista": "local"},
    )

    assert respuesta.status_code == 200
    assert capturado["sin_leyenda"] is True
    assert capturado["zoom"] == 0.5
    assert capturado["vista"] == "local"


def test_catalogo_zip_sin_leyenda_pasa_la_opcion(app, client, monkeypatch):
    ana = _usuario("ana", "ana")
    job = _preparar(app, ana)
    _login(client, "ana")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    capturado = []

    def falso(*args, **kwargs):
        capturado.append(kwargs)
        return png

    monkeypatch.setattr(
        "app.services.catalog_export.mapa_planta", falso
    )
    monkeypatch.setattr(
        "app.services.catalog_export.mapa_perfil", falso
    )

    respuesta = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo.zip",
        query_string={
            "plantas": "1",
            "perfiles": "ambos",
            "sin_leyenda": "1",
            "zoom": "0.5",
        },
    )

    assert respuesta.status_code == 200
    assert capturado
    assert all(kwargs["sin_leyenda"] is True for kwargs in capturado)
    assert all(kwargs["zoom"] == 0.5 for kwargs in capturado)


def test_catalogo_explica_descargas_y_completo_solo_admin(app, client):
    ana = _usuario("ana", "ana")
    _usuario("beto", "beto")
    job = _preparar(app, ana)

    _login(client, "tester")
    admin_html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"
    ).get_data(as_text=True)
    assert "Descargar catálogo completo" in admin_html
    assert "No incluye arribos" in admin_html
    assert "Sin mapas" in admin_html
    assert "js-catalogo-completo" in admin_html
    assert "Ver eventos y arribos" in admin_html
    assert "puede tardar varios minutos" in admin_html
    assert "data-nombre=" in admin_html

    _login(client, "ana")
    analista_html = client.get(
        f"/jobs/{job.id}/resultados/catalogos/seisan/catalogo"
    ).get_data(as_text=True)
    assert "Descargar catálogo completo" not in analista_html
    assert "Ver eventos y arribos" not in analista_html
    assert "js-catalogo-completo" not in analista_html
