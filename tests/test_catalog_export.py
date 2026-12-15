"""Pruebas de territorios y radio de influencia del catálogo."""

from __future__ import annotations

import pytest

from app.services import catalog_export


def test_radio_influencia_por_magnitud():
    assert catalog_export._radio_influencia("3.9") == 200
    assert catalog_export._radio_influencia("4.0") == 300
    assert catalog_export._radio_influencia("5.5") == 400
    assert catalog_export._radio_influencia("6.1") == 500
    assert catalog_export._radio_influencia("") == 200


def test_evento_otros_dentro_del_radio_va_a_nacional(monkeypatch):
    monkeypatch.setattr(
        catalog_export.ubicacion,
        "distancia_chile_km",
        lambda _lat, _lon: 150.0,
    )
    evento = {"territorio": "Otros", "lat": 0.0, "lon": 0.0, "mag": "3.0"}

    assert catalog_export._categoria_planta(evento) == "Nacional"


def test_evento_otros_fuera_del_radio_queda_en_otros(monkeypatch):
    monkeypatch.setattr(
        catalog_export.ubicacion,
        "distancia_chile_km",
        lambda _lat, _lon: 250.0,
    )
    evento = {"territorio": "Otros", "lat": 0.0, "lon": 0.0, "mag": "3.0"}

    assert catalog_export._categoria_planta(evento) == "Otros"


def test_magnitud_grande_amplia_el_radio(monkeypatch):
    monkeypatch.setattr(
        catalog_export.ubicacion,
        "distancia_chile_km",
        lambda _lat, _lon: 350.0,
    )
    evento = {"territorio": "Otros", "lat": 0.0, "lon": 0.0, "mag": "5.5"}

    assert catalog_export._categoria_planta(evento) == "Nacional"


def test_preparar_catalogo_separa_plantas_por_territorio(monkeypatch, tmp_path):
    columnas = ["Fecha_Hora", "Latitud", "Longitud", "Prof.", "Mag.", "Tipo_mag."]
    filas = [
        {
            "Fecha_Hora": "2026-10-01 00:00:00",
            "Latitud": "-30.0",
            "Longitud": "-71.0",
            "Prof.": "10.0",
            "Mag.": "3.0",
            "Tipo_mag.": "ML",
            "_fila": 0,
        }
    ]
    eventos = [
        {"lat": -30.0, "lon": -71.0, "latitud": -30.0, "longitud": -71.0, "mag": "3.0"},
        {"lat": -27.0, "lon": -109.0, "latitud": -27.0, "longitud": -109.0, "mag": "3.0"},
        {"lat": 0.0, "lon": 0.0, "latitud": 0.0, "longitud": 0.0, "mag": "3.0"},
    ]
    monkeypatch.setattr(catalog_export, "leer_todo", lambda *args, **kwargs: (columnas, filas))
    monkeypatch.setattr(catalog_export.plots, "eventos_catalogo", lambda *args: eventos)

    def categorizar(lista):
        for evento in lista:
            evento["territorio"] = (
                "Insular" if evento["lon"] < -100 else "Otros"
                if evento["lon"] == 0 else "Nacional"
            )

    monkeypatch.setattr(catalog_export.panels, "categorizar_territorio", categorizar)
    monkeypatch.setattr(
        catalog_export.ubicacion,
        "distancia_chile_km",
        lambda _lat, _lon: 250.0,
    )

    datos = catalog_export.preparar_catalogo(
        tmp_path, "catalogo.csv", "seisan"
    )

    assert [planta["clave"] for planta in datos["plantas"]] == [
        "nacional",
        "insular",
        "otros",
    ]
    assert [planta["total"] for planta in datos["plantas"]] == [1, 1, 1]
    assert datos["ids_filtrados"] == ["seisan:000000"]


def test_evento_insular_conserva_su_territorio(monkeypatch):
    monkeypatch.setattr(
        catalog_export.ubicacion,
        "distancia_chile_km",
        lambda _lat, _lon: 250.0,
    )
    evento = {"territorio": "Insular", "lat": 0.0, "lon": 0.0, "mag": "3.0"}

    assert catalog_export._categoria_planta(evento) == "Insular"


def test_orden_para_mapa_deja_los_percibidos_al_final():
    eventos = [
        {"id": 1, "percibido": "S"},
        {"id": 2, "percibido": "N"},
        {"id": 3},
        {"id": 4, "percibido": "s"},
    ]

    ordenados = catalog_export._orden_para_mapa(eventos)

    assert [evento["id"] for evento in ordenados] == [2, 3, 1, 4]


def test_mapa_planta_sin_leyenda_y_con_percibidos_al_final(
    monkeypatch, tmp_path
):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    planta = {
        "clave": "nacional",
        "titulo": "Chile continental",
        "territorio": "Nacional",
        "eventos": [
            {"id": 1, "percibido": "S"},
            {"id": 2, "percibido": "N"},
        ],
        "total": 2,
    }

    catalog_export.mapa_planta(
        tmp_path,
        planta,
        "seisan",
        cache_key="clave",
        resumen={},
    )

    args, kwargs = llamadas[0]
    assert kwargs["leyenda"] is False
    assert kwargs["sospechosos"] is False
    assert [item["etiqueta"] for item in kwargs["leyenda_items"]] == [
        "Sismo no percibido",
        "Sismo percibido",
    ]
    assert [evento["id"] for evento in args[1]] == [2, 1]
    assert catalog_export.VERSION_MAPAS in args[4]


def test_mapa_perfil_sin_leyenda_y_con_percibidos_al_final(
    monkeypatch, tmp_path
):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    datos = {
        "eventos": [
            {"perfil": "P001", "percibido": "S"},
            {"perfil": "P001", "percibido": "N"},
            {"perfil": "P002", "percibido": "N"},
        ]
    }

    catalog_export.mapa_perfil(
        tmp_path,
        datos,
        "seisan",
        "P001",
        cache_key="clave",
        resumen={},
        modo="perfil",
    )

    args, kwargs = llamadas[0]
    assert kwargs["leyenda"] is False
    assert kwargs["sospechosos"] is False
    assert [item["etiqueta"] for item in kwargs["leyenda_items"]] == [
        "Sismo no percibido",
        "Sismo percibido",
    ]
    assert [evento["percibido"] for evento in args[1]] == ["N", "S"]
    assert catalog_export.VERSION_MAPAS in args[4]


def test_mapa_planta_sin_leyenda_quita_encabezado(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    planta = {
        "clave": "nacional",
        "titulo": "Chile continental",
        "territorio": "Nacional",
        "eventos": [{"id": 1, "percibido": "S"}],
        "total": 1,
    }

    catalog_export.mapa_planta(
        tmp_path,
        planta,
        "seisan",
        cache_key="clave",
        resumen={"titulo": "Catálogo"},
        sin_leyenda=True,
    )

    args, kwargs = llamadas[0]
    assert args[3] is None
    assert "|sinleyenda" in args[4]
    assert args[4].endswith("|zoom:1.00")
    assert kwargs["leyenda"] is False
    assert kwargs["leyenda_items"] is None
    assert kwargs["zoom"] == 1.0


def test_mapa_perfil_sin_leyenda_quita_encabezado(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    datos = {"eventos": [{"perfil": "P001", "percibido": "N"}]}

    catalog_export.mapa_perfil(
        tmp_path,
        datos,
        "seisan",
        "P001",
        cache_key="clave",
        resumen={"titulo": "Catálogo"},
        sin_leyenda=True,
    )

    args, kwargs = llamadas[0]
    assert args[3] is None
    assert "|sinleyenda" in args[4]
    assert args[4].endswith("|zoom:1.00")
    assert kwargs["leyenda"] is False
    assert kwargs["leyenda_items"] is None
    assert kwargs["zoom"] == 1.0


def test_vista_local_solo_con_eventos_agrupados():
    agrupados = [
        {"latitud": -30.0, "longitud": -71.0},
        {"latitud": -31.0, "longitud": -72.0},
    ]
    dispersos = [
        {"latitud": -30.0, "longitud": -71.0},
        {"latitud": -40.0, "longitud": -73.0},
    ]

    assert catalog_export._tiene_vista_local(agrupados) is True
    assert catalog_export._tiene_vista_local(dispersos) is False
    assert catalog_export._tiene_vista_local([]) is False


def test_extent_local_agrega_margen():
    eventos = [
        {"latitud": -30.0, "longitud": -71.0},
        {"latitud": -31.0, "longitud": -72.0},
    ]

    assert catalog_export._extent_local(eventos) == (
        -72.5,
        -70.5,
        -31.5,
        -29.5,
    )


def test_mapa_planta_local_usa_extent(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    planta = {
        "clave": "nacional",
        "titulo": "Chile continental",
        "territorio": "Nacional",
        "eventos": [
            {"latitud": -30.0, "longitud": -71.0},
            {"latitud": -31.0, "longitud": -72.0},
        ],
        "total": 2,
        "vista_local": True,
    }

    catalog_export.mapa_planta(
        tmp_path,
        planta,
        "seisan",
        cache_key="clave",
        resumen={},
        vista="local",
    )

    args, kwargs = llamadas[0]
    assert kwargs["extent"] == (-72.5, -70.5, -31.5, -29.5)
    assert kwargs["contexto"] is None
    assert "|vista:local" in args[4]


def test_mapa_planta_local_no_disponible_usa_regional(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    planta = {
        "clave": "nacional",
        "titulo": "Chile continental",
        "territorio": "Nacional",
        "eventos": [{"latitud": -30.0, "longitud": -71.0}],
        "total": 1,
        "vista_local": False,
    }

    catalog_export.mapa_planta(
        tmp_path,
        planta,
        "seisan",
        cache_key="clave",
        resumen={},
        vista="local",
    )

    args, kwargs = llamadas[0]
    assert kwargs["extent"] is None
    assert "|vista:regional" in args[4]


def test_mapa_perfil_auto_usa_contexto_regional(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    datos = {
        "eventos": [
            {
                "perfil": "P001",
                "latitud": -30.0,
                "longitud": -71.0,
                "percibido": "N",
            },
            {
                "perfil": "P001",
                "latitud": -32.0,
                "longitud": -73.0,
                "percibido": "N",
            },
        ]
    }

    catalog_export.mapa_perfil(
        tmp_path,
        datos,
        "seisan",
        "P001",
        cache_key="clave",
        resumen={},
        modo="auto",
    )

    args, kwargs = llamadas[0]
    # extender_extent recibe (lat, lon), no (lon, lat).
    assert kwargs["contexto"] == (-31.0, -72.0)
    assert kwargs["contexto_margen"] == (2.0, 1.5)
    assert "|ctxperfil" in args[4]


def test_mapa_perfil_solo_no_usa_contexto(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    datos = {
        "eventos": [
            {
                "perfil": "P001",
                "latitud": -30.0,
                "longitud": -71.0,
                "percibido": "N",
            }
        ]
    }

    catalog_export.mapa_perfil(
        tmp_path,
        datos,
        "seisan",
        "P001",
        cache_key="clave",
        resumen={},
        modo="perfil",
    )

    args, kwargs = llamadas[0]
    assert kwargs["contexto"] is None
    assert kwargs["contexto_margen"] is None
    assert "|ctxperfil" not in args[4]


def test_txt_catalogo_formato_exacto(tmp_path):
    filas = [
        {
            "Fecha_Hora": "2026-07-15  00:19:57",
            "Latitud": "-32.600",
            "Longitud": "-71.800",
            "Prof.": "27.9",
            "Mag.": "3.1",
            "Tipo_mag.": "MLv",
            "Percep.": "N",
            "Referencia": "31.95 km al NO de Quintero",
        }
    ]

    texto = catalog_export.txt_catalogo(filas, tmp_path)

    assert texto == (
        "2026-07-15 00:19:57\t-32.600\t-71.800\t27.9\t3.1\tMLv\tN\t"
        "31.95 km al NO de Quintero\n"
    )


def test_txt_catalogo_calcula_referencia_y_usa_guiones(tmp_path):
    (tmp_path / "localidades.csv").write_text(
        "Nombre,Lon,Lat\nQuintero,-71.530,-32.780\n",
        encoding="utf-8",
    )
    filas = [
        {
            "Fecha_Hora": "2026-07-15 00:19:57",
            "Latitud": "-32.600",
            "Longitud": "-71.800",
            "Prof.": "27.9",
            "Mag.": "3.1",
            "Tipo_mag.": "MLv",
        }
    ]

    texto = catalog_export.txt_catalogo(filas, tmp_path)

    campos = texto.rstrip("\n").split("\t")
    assert len(campos) == 8
    assert campos[6] == "--"
    assert campos[7].endswith(" km al NO de Quintero")
    distancia = campos[7].split(" ", 1)[0]
    assert distancia.replace(".", "", 1).isdigit()


def test_txt_catalogo_sin_localidad_usa_guiones(monkeypatch, tmp_path):
    monkeypatch.setattr(
        catalog_export, "_localidades_catalogo", lambda _workspace: []
    )
    filas = [
        {
            "Fecha_Hora": "2026-07-15 00:19:57",
            "Latitud": "-32.600",
            "Longitud": "-71.800",
            "Prof.": "27.9",
            "Mag.": "3.1",
            "Tipo_mag.": "MLv",
        }
    ]

    texto = catalog_export.txt_catalogo(filas, tmp_path)

    assert texto.rstrip("\n").split("\t")[7] == "--"


def test_leeme_catalogo_explica_el_txt():
    texto = catalog_export.leeme_catalogo(
        "Seisan", 12, "Sin filtros", "job-1"
    )

    assert "catalogo.txt" in texto
    assert "una línea por evento" in texto
    assert "-- significa dato no disponible" in texto
    assert "localidad más cercana" in texto
    assert "AAAA-MM-DD HH:MM:SS" in texto


def test_preparar_catalogo_usa_cache_por_archivo(monkeypatch, tmp_path):
    catalog_export.limpiar_cache()
    columnas = ["Fecha_Hora", "Latitud", "Longitud", "Prof.", "Mag.", "Tipo_mag."]
    filas = [
        {
            "Fecha_Hora": "2026-10-01 00:00:00",
            "Latitud": "-30.0",
            "Longitud": "-71.0",
            "Prof.": "10.0",
            "Mag.": "3.0",
            "Tipo_mag.": "ML",
        }
    ]
    llamadas = []

    def leer(*args, **kwargs):
        llamadas.append(args)
        return columnas, filas

    monkeypatch.setattr(catalog_export, "leer_todo", leer)
    monkeypatch.setattr(
        catalog_export.plots, "eventos_catalogo", lambda *args: []
    )
    monkeypatch.setattr(
        catalog_export.panels, "categorizar_territorio", lambda _e: None
    )

    primero = catalog_export.preparar_catalogo(tmp_path, "catalogo.csv", "seisan")
    segundo = catalog_export.preparar_catalogo(tmp_path, "catalogo.csv", "seisan")

    assert primero is segundo
    assert len(llamadas) == 1


def test_preparar_catalogo_genera_txt_solo_al_pedirlo(monkeypatch, tmp_path):
    columnas = ["Fecha_Hora", "Latitud", "Longitud", "Prof.", "Mag.", "Tipo_mag."]
    filas = [
        {
            "Fecha_Hora": "2026-10-01 00:00:00",
            "Latitud": "-30.0",
            "Longitud": "-71.0",
            "Prof.": "10.0",
            "Mag.": "3.0",
            "Tipo_mag.": "ML",
            "_fila": 0,
        }
    ]
    monkeypatch.setattr(
        catalog_export, "leer_todo", lambda *args, **kwargs: (columnas, filas)
    )
    monkeypatch.setattr(
        catalog_export.plots, "eventos_catalogo", lambda *args: []
    )
    monkeypatch.setattr(
        catalog_export.panels, "categorizar_territorio", lambda _e: None
    )
    monkeypatch.setattr(
        catalog_export, "txt_catalogo", lambda *args: "TEXTO"
    )
    monkeypatch.setattr(
        catalog_export, "_opciones_filtro", lambda *args: ([], [])
    )
    catalog_export.limpiar_cache()

    sin_txt = catalog_export.preparar_catalogo(
        tmp_path, "catalogo.csv", "seisan", incluir_txt=False
    )
    con_txt = catalog_export.preparar_catalogo(
        tmp_path, "catalogo.csv", "seisan", incluir_txt=True
    )

    assert sin_txt["txt"] == ""
    assert con_txt["txt"] == "TEXTO"


def test_mapa_otros_incluye_contexto_chileno(monkeypatch, tmp_path):
    llamadas = []

    def falso(*args, **kwargs):
        llamadas.append((args, kwargs))
        return b"png"

    monkeypatch.setattr(catalog_export.plots, "generar_mapa_grupo", falso)
    monkeypatch.setattr(
        catalog_export.ubicacion,
        "punto_cercano_chile",
        lambda _lat, _lon: (-36.5, -73.0),
    )
    planta = {
        "clave": "otros",
        "titulo": "Otros",
        "territorio": None,
        "eventos": [{"id": 1, "lat": -37.0, "lon": -95.0, "percibido": "N"}],
        "total": 1,
    }

    catalog_export.mapa_planta(
        tmp_path,
        planta,
        "eventquery",
        cache_key="clave",
        resumen={},
    )

    args, kwargs = llamadas[0]
    assert kwargs["contexto"] == (-36.5, -73.0)
    assert "|ctx:-36.500,-73.000" in args[4]


def test_aplicar_zoom_amplia_y_reduce_alrededor_del_centro():
    from app.services.extent import aplicar_zoom

    extent = (-72.0, -70.0, -34.0, -32.0)

    assert aplicar_zoom(extent, 0.5) == (-73.0, -69.0, -35.0, -31.0)
    assert aplicar_zoom(extent, 2.0) == (-71.5, -70.5, -33.5, -32.5)
    assert aplicar_zoom(extent, 1.0) == extent
    assert aplicar_zoom(None, 0.5) is None
    assert aplicar_zoom(extent, 2.0, centro=(-30.0, -33.0)) == (
        -30.5,
        -29.5,
        -33.5,
        -32.5,
    )


def test_extender_extent_incluye_punto_y_margen():
    from app.services.extent import extender_extent

    extent = (-98.0, -95.0, -38.0, -36.0)

    lon_min, lon_max, lat_min, lat_max = extender_extent(
        extent, (-36.5, -73.0)
    )

    assert (lon_min, lon_max) == (-98.0, -71.0)
    assert lat_max - lat_min == pytest.approx(27.0 / 2.0)
    assert (lat_min + lat_max) / 2 == pytest.approx(-36.5)


def test_eventos_catalogo_usa_clasificacion_cacheada(monkeypatch):
    from app.services import plots

    monkeypatch.setattr(
        plots,
        "_eventos",
        lambda *args, **kwargs: [
            {
                "lat": -30.0,
                "lon": -71.0,
                "latitud": -30.0,
                "longitud": -71.0,
            }
        ],
    )

    def no_recalcular():
        raise AssertionError("no debe recalcular perfiles")

    monkeypatch.setattr(plots, "_perfiles", no_recalcular)

    eventos = plots.eventos_catalogo(
        "catalogo.csv",
        [{"_fila": 0}],
        "seiscomp",
        clasificaciones={
            "0": {
                "perfil": "P001",
                "along_km": 10.0,
                "perp_km": 2.0,
                "residuo_km": 1.0,
                "sospechoso": True,
            }
        },
    )

    assert eventos[0]["perfil"] == "P001"
    assert eventos[0]["sospechoso"] is True
    assert eventos[0]["residuo_km"] == 1.0
