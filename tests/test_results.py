"""Pruebas de construcción y lectura de las tablas de resultados."""

from __future__ import annotations

import json

from app.services.results import (
    _insertar_frontera,
    cargar_indice,
    construir_resultados,
    exportar_csv,
    leer_csv,
    leer_tabla,
)


def _escribir(workspace, relativa, contenido):
    ruta = workspace / relativa
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


def _preparar_workspace(tmp_path):
    workspace = tmp_path / "ws"
    _escribir(
        workspace,
        "datos/no_pub_desde_2_5_estricto.csv",
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista,"
        "Publicado_en,Estado,Dt_otra_seg,Dist_otra_km,Analista_otra\n"
        "0,2026-10-13 09:55:59,-23.007,-69.027,128.5,2.8,ML,elena,,"
        "Sin coincidencia,,,\n",
    )
    _escribir(
        workspace,
        "datos/atribucion_seisan.csv",
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "0,2026-10-03 15:53:56,-29.519,-72.594,30.0,2.8,ML,S,"
        "2026-10-03  15:53:56,-29.519,-72.594,30.0,2.8,ML,beto,0.0,0.0,0.0,0.0,1,seisan\n"
        "2,2026-10-05 13:10:57,-21.157,-70.324,50.0,3.2,ML,S,"
        "2026-10-05  13:10:57,-21.157,-70.324,44.3,2.7,ML,dani,0.0,0.0,0.0,0.0,1,seisan\n",
    )
    _escribir(
        workspace,
        "informes/rep_publica_estricto.txt",
        "fecha_hora\tlatitud\tlongitud\tprof\tmag\ttipomag\treferencia\tpercibido\n"
        "2026-10-03 15:53:56\t-29.519\t-72.594\t30.0\t2.8\tML\tCoquimbo\tS\n"
        "2026-10-03 15:53:57\t-29.519\t-72.594\t30.0\t2.8\tML\tCoquimbo\tS\n",
    )
    _escribir(
        workspace,
        "datos/salida_collect.csv",
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-10-03  15:53:56,-29.519,-72.594,30.0,2.8,ML,beto\n",
    )
    return workspace


def test_construir_resultados_normaliza_y_cuenta(app, tmp_path):
    workspace = _preparar_workspace(tmp_path)

    with app.app_context():
        indice = construir_resultados(workspace)

    assert indice["no_publicados"]["seisan"]["filas"] == 1
    assert indice["no_actualizados"]["seisan"]["filas"] == 1
    assert indice["repetidos"]["publica_estricto"]["filas"] == 2
    assert indice["catalogos"]["seisan"]["filas"] == 1

    no_pub = (workspace / "resultados/no_publicados_seisan.csv").read_text(encoding="utf-8-sig")
    assert no_pub.splitlines()[0].startswith("Fecha_Hora")
    assert "elena" in no_pub

    no_act = (workspace / "resultados/no_actualizados_seisan.csv").read_text(encoding="utf-8-sig")
    assert "dani" in no_act
    assert "beto" not in no_act
    assert "prof, mag" in no_act


def test_construir_resultados_conserva_cobertura_de_picks(app, tmp_path):
    workspace = _preparar_workspace(tmp_path)
    picks = _escribir(
        workspace,
        "resultados/revision_picks_seiscomp.csv",
        "evento,sin_picar_n,no_usadas_n\nseiscomp:1,2,0\n",
    )
    viejo = _escribir(workspace, "resultados/viejo.csv", "columna\nvalor\n")

    with app.app_context():
        construir_resultados(workspace)

    assert picks.is_file()
    assert "seiscomp:1" in picks.read_text(encoding="utf-8")
    assert not viejo.exists()


def test_leer_tabla_busca_ordena_y_pagina(app, tmp_path):
    workspace = _preparar_workspace(tmp_path)
    with app.app_context():
        construir_resultados(workspace)

    tabla = leer_tabla(workspace, "no_publicados_seisan.csv")
    assert tabla["existe"] is True
    assert tabla["total"] == 1
    assert tabla["columnas"][0] == "Fecha_Hora"

    filtrada = leer_tabla(workspace, "no_publicados_seisan.csv", q="elena")
    assert filtrada["total"] == 1
    vacia = leer_tabla(workspace, "no_publicados_seisan.csv", q="nadie")
    assert vacia["total"] == 0

    repetidos = leer_tabla(workspace, "repetidos_publica_estricto.csv", per_page=1)
    assert repetidos["total"] == 2
    assert repetidos["pages"] == 2
    assert len(repetidos["filas"]) == 1
    segunda = leer_tabla(workspace, "repetidos_publica_estricto.csv", per_page=1, page=2)
    assert segunda["page"] == 2
    assert len(segunda["filas"]) == 1


def test_leer_tabla_no_permite_salir_del_workspace(app, tmp_path):
    workspace = _preparar_workspace(tmp_path)
    with app.app_context():
        construir_resultados(workspace)

    tabla = leer_tabla(workspace, "../../etc/passwd")
    assert tabla["existe"] is False
    assert tabla["filas"] == []


def _workspace_tabla(tmp_path):
    workspace = tmp_path / "tabla"
    (workspace / "resultados").mkdir(parents=True)
    (workspace / "resultados" / "demo.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Analista\n"
        "0,2026-10-01 00:00:00,-30.000,-71.000,10.0,2.5,ML,ana\n"
        "1,2026-10-02 00:00:00,-25.000,-70.000,20.0,3.5,ML,beto\n"
        "2,2026-10-03 00:00:00,-20.000,-69.000,30.0,4.5,ML,cris\n",
        encoding="utf-8",
    )
    return workspace


def test_filtros_numericos_y_de_texto(app, tmp_path):
    workspace = _workspace_tabla(tmp_path)

    tabla = leer_tabla(workspace, "demo.csv", filtros={"Mag.": ">=3"})
    assert tabla["total"] == 2
    assert {fila["Analista"] for fila in tabla["filas"]} == {"beto", "cris"}

    tabla = leer_tabla(workspace, "demo.csv", filtros={"Latitud": "-26..-19"})
    assert tabla["total"] == 2

    tabla = leer_tabla(workspace, "demo.csv", filtros={"Analista": "beto"})
    assert tabla["total"] == 1
    assert tabla["filas"][0]["Mag."] == "3.5"

    tabla = leer_tabla(
        workspace,
        "demo.csv",
        filtros={"Mag.": ">=3", "Latitud": "<=-22"},
    )
    assert tabla["total"] == 1
    assert tabla["filas"][0]["Analista"] == "beto"


def test_filtro_de_fecha_incluye_todo_el_dia_final(app, tmp_path):
    workspace = tmp_path / "fechas"
    (workspace / "resultados").mkdir(parents=True)
    (workspace / "resultados" / "demo.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud\n"
        "0,2026-10-01 08:00:00,-30.0,-71.0\n"
        "1,2026-10-31 23:30:00,-31.0,-72.0\n",
        encoding="utf-8",
    )

    tabla = leer_tabla(
        workspace,
        "demo.csv",
        filtros={"Fecha_Hora": "2026-10-01..2026-10-31"},
    )
    assert tabla["total"] == 2

    tabla = leer_tabla(
        workspace, "demo.csv", filtros={"Fecha_Hora": "<=2026-10-31"}
    )
    assert tabla["total"] == 2

    tabla = leer_tabla(
        workspace, "demo.csv", filtros={"Fecha_Hora": ">=2026-10-31"}
    )
    assert tabla["total"] == 1

    tabla = leer_tabla(
        workspace, "demo.csv", filtros={"Fecha_Hora": ">2026-10-31"}
    )
    assert tabla["total"] == 0


def test_filtros_se_combinan_con_busqueda_y_orden(app, tmp_path):
    workspace = _workspace_tabla(tmp_path)

    tabla = leer_tabla(
        workspace,
        "demo.csv",
        q="2026-10",
        filtros={"Mag.": ">=3"},
        sort="Mag.",
        direccion="desc",
        per_page=1,
    )
    assert tabla["total"] == 2
    assert tabla["pages"] == 2
    assert tabla["filas"][0]["Mag."] == "4.5"
    assert tabla["filas"][0]["_fila"] == 2

    segunda = leer_tabla(
        workspace,
        "demo.csv",
        filtros={"Mag.": ">=3"},
        sort="Mag.",
        direccion="desc",
        per_page=1,
        page=2,
    )
    assert segunda["filas"][0]["Mag."] == "3.5"


def test_orden_por_prioridad_de_revision(app, tmp_path):
    workspace = tmp_path / "revision"
    (workspace / "resultados").mkdir(parents=True)
    (workspace / "resultados" / "demo.csv").write_text(
        "revision,revision_orden\nBaja,3\nAlta,1\n—,4\nMedia,2\n",
        encoding="utf-8",
    )

    tabla = leer_tabla(workspace, "demo.csv", sort="revision")

    assert [fila["revision"] for fila in tabla["filas"]] == [
        "Alta",
        "Media",
        "Baja",
        "—",
    ]
    assert "revision_orden" not in tabla["columnas"]


def test_exportar_filtrado_incluye_todas_las_filas(app, tmp_path):
    workspace = _workspace_tabla(tmp_path)

    datos, total = exportar_csv(workspace, "demo.csv", filtros={"Mag.": ">=3"})
    assert total == 2
    texto = datos.decode("utf-8-sig")
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    assert len(lineas) == 3
    assert "beto" in texto
    assert "cris" in texto
    assert "ana" not in texto
    assert datos.startswith(b"\xef\xbb\xbf")


def test_tabla_incluye_frontera_y_ordena_por_distancia(app, tmp_path, monkeypatch):
    workspace = _workspace_tabla(tmp_path)

    def _anotar(filas, lat, lon):
        distancias = [30.0, 10.0, None]
        for fila, km in zip(filas, distancias):
            fila["Frontera_km"] = km
            fila["Frontera"] = "—" if km is None else f"Argentina — {km:.1f} km"
        return filas

    monkeypatch.setattr("app.services.results.borders.anotar_filas", _anotar)

    tabla = leer_tabla(workspace, "demo.csv", sort="Frontera")

    assert "Frontera" in tabla["columnas"]
    assert [fila["Frontera_km"] for fila in tabla["filas"]] == [10.0, 30.0, None]
    assert tabla["filas"][0]["Frontera"] == "Argentina — 10.0 km"

    datos, total = exportar_csv(workspace, "demo.csv")
    texto = datos.decode("utf-8-sig")
    assert total == 3
    assert "Frontera" in texto.splitlines()[0]
    assert "Argentina — 10.0 km" in texto


def test_exportar_sin_resultados_devuelve_vacio(app, tmp_path):
    workspace = tmp_path / "vacio"
    (workspace / "resultados").mkdir(parents=True)

    datos, total = exportar_csv(workspace, "no_existe.csv")

    assert datos == b""
    assert total == 0


def test_frontera_se_inserta_despues_de_publicado_en():
    columnas = ["Analista", "Publicado_en", "Estado"]
    assert _insertar_frontera(columnas) == [
        "Analista",
        "Publicado_en",
        "Frontera",
        "Estado",
    ]


def test_frontera_se_inserta_despues_de_analista_sin_publicado():
    columnas = ["Analista", "Estado"]
    assert _insertar_frontera(columnas) == [
        "Analista",
        "Frontera",
        "Estado",
    ]


def test_leer_csv_cache_entrega_copias_y_se_invalida(tmp_path):
    ruta = tmp_path / "demo.csv"
    ruta.write_text(",A,B\n0,1,2\n", encoding="utf-8")

    columnas1, filas1 = leer_csv(ruta)
    columnas2, filas2 = leer_csv(ruta)

    assert columnas1 == columnas2
    assert filas1 == filas2
    assert filas1 is not filas2
    assert filas1[0] is not filas2[0]

    filas1[0]["A"] = "modificado"
    _columnas, filas3 = leer_csv(ruta)
    assert filas3[0]["A"] == "1"

    ruta.write_text(",A,B\n0,999,2\n", encoding="utf-8")
    _columnas, filas4 = leer_csv(ruta)
    assert filas4[0]["A"] == "999"


def test_construir_resultados_copia_excluidos(app, tmp_path):
    workspace = _preparar_workspace(tmp_path)
    _escribir(
        workspace,
        "datos/excluidos.csv",
        ",Fecha_Hora,Analista\n"
        "0,2026-10-01  00:00:00,ana\n"
        "1,2026-10-02  03:04:05,beto\n",
    )

    with app.app_context():
        indice = construir_resultados(workspace)

    info = indice["excluidos"]["seisan"]
    assert info["filas"] == 2
    assert info["archivo"] == "excluidos_seisan.csv"
    archivo = workspace / "resultados" / "excluidos_seisan.csv"
    assert archivo.is_file()
    texto = archivo.read_text(encoding="utf-8-sig")
    assert "Fecha_Hora,Analista" in texto
    assert "ana" in texto
    assert "beto" in texto


def test_cargar_indice_agrega_excluidos_de_trabajo_anterior(tmp_path):
    _escribir(
        tmp_path,
        "datos/excluidos.csv",
        ",Fecha_Hora,Analista\n0,2026-10-01  00:00:00,ana\n",
    )
    resultados = tmp_path / "resultados"
    resultados.mkdir()
    (resultados / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {},
                "no_actualizados": {},
                "repetidos": {},
                "catalogos": {},
            }
        ),
        encoding="utf-8",
    )

    indice = cargar_indice(tmp_path)

    assert indice["excluidos"]["seisan"]["archivo"] == "datos/excluidos.csv"
    assert indice["excluidos"]["seisan"]["filas"] == 1
    assert indice["excluidos"]["seisan"]["columnas"] == ["Fecha_Hora", "Analista"]


def test_cargar_indice_cache_entrega_copias_y_se_invalida(tmp_path):
    resultados = tmp_path / "resultados"
    resultados.mkdir()
    ruta = resultados / "indice.json"
    base = {
        "no_publicados": {},
        "no_actualizados": {},
        "repetidos": {},
        "catalogos": {},
    }
    ruta.write_text(json.dumps(base), encoding="utf-8")

    primero = cargar_indice(tmp_path)
    segundo = cargar_indice(tmp_path)

    assert primero == segundo
    assert primero is not segundo

    primero["catalogos"]["x"] = {}
    tercero = cargar_indice(tmp_path)
    assert "x" not in tercero["catalogos"]

    base["catalogos"] = {"seiscomp": {"archivo": "x", "filas": 1}}
    ruta.write_text(json.dumps(base), encoding="utf-8")
    cuarto = cargar_indice(tmp_path)
    assert "seiscomp" in cuarto["catalogos"]
