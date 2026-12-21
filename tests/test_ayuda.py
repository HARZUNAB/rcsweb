"""Pruebas del glosario y la ayuda contextual."""

from __future__ import annotations

from app.services import glossary


def test_glosario_tiene_los_terminos_clave():
    claves = {
        "cruce_eventquery",
        "cruce_preferente",
        "cruce_no_preferente",
        "cobertura_debil",
        "indicio_debil",
        "residual_extremo",
        "patron_puntual",
        "patron_sin_fase",
        "peso",
        "fase_fuerte",
        "residual_temporal",
        "parametros_actualizados",
        "wadati",
        "picks_faltantes",
        "sin_picar",
        "picada_no_usada",
        "senal_pendiente",
        "senal_clara",
        "sin_senal_clara",
        "cobertura_picks",
        "prioridad_picks",
        "radio_picks",
        "revision_solucion",
        "revision_publicacion",
        "revision_mixta",
        "revision_trabajo_agrupado",
        "revision_activas",
        "revision_solo_cerradas",
        "revision_correo_enviado",
        "revision_correo_pendiente",
        "revision_otro_trabajo",
        "revision_datos_cambiados",
        "seguimiento_calidad",
        "caso_calidad",
        "episodio_calidad",
        "verificacion_calidad",
        "verificacion_confirmado",
        "verificacion_discrepancia",
        "verificacion_pendiente",
        "verificacion_ambiguo",
        "verificacion_no_verificable",
        "resultado_observado",
        "reincidencia",
    }
    for clave in claves:
        dato = glossary.definicion(clave)
        assert dato is not None, clave
        assert dato["titulo"]
        assert dato["texto"]

    grupos = glossary.grupos()
    incluidas = {
        termino["clave"]
        for grupo in grupos
        for termino in grupo["terminos"]
    }
    assert claves <= incluidas
    assert incluidas == set(glossary.TERMINOS)


def test_pagina_ayuda_requiere_sesion(client):
    respuesta = client.get("/ayuda")
    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]


def test_termino_solucion_alternativa_explica_el_criterio():
    dato = glossary.definicion("origen_alternativo")
    assert dato is not None
    assert dato["titulo"] == "Solución alternativa"
    assert "elegido por más fases usadas" in dato["texto"]
    assert "supera estrictamente en fases" in dato["texto"]
    assert "naranja como comparación" in dato["texto"]
    assert "reemplaza" not in dato["texto"]


def test_terminos_preferida_y_colores_de_senal():
    preferida = glossary.definicion("origen_preferido")
    assert preferida is not None
    assert preferida["titulo"] == "Solución preferida"
    assert "no se reemplaza automáticamente" in preferida["texto"]
    assert "solución preferente" in preferida["texto"]

    colores = glossary.definicion("colores_senal")
    assert colores is not None
    assert colores["titulo"] == "Colores de la señal"
    assert "Verde: P+S" in colores["texto"]
    assert "Amarillo: Solo P o Dudosa" in colores["texto"]
    assert "Celeste: Solo S" in colores["texto"]
    assert "Gris: Débil" in colores["texto"]


def test_pagina_ayuda_lista_el_glosario(client, login):
    login()
    respuesta = client.get("/ayuda")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Glosario de términos" in html
    assert "Cobertura débil" in html
    assert "Indicio débil" in html
    assert "Residual extremo" in html
    assert "Cruce con la referencia" in html
    assert "Solución preferente" in html
    assert "Solución no preferente" in html
    assert "Solución preferida" in html
    assert "Colores de la señal" in html
    assert "Fase fuerte" in html
    assert "Residual temporal" in html
    assert "Parámetros actualizados" in html
    assert "Wadati" in html
    assert "Vp/Vs" in html
    assert "Estaciones cercanas sin aportar" in html
    assert "Señal pendiente" in html
    assert "Cobertura de picks" in html
    assert "Seguimiento de calidad" in html
    assert "Agrupación por trabajo" in html
    assert "Activas: N" in html
    assert "Solo cerradas" in html
    assert "Caso de calidad" in html
    assert "Estado observado" in html
    assert "Reincidencia" in html


def test_glosario_seguimiento_de_calidad_agrupado():
    grupos = {grupo["clave"]: grupo for grupo in glossary.grupos()}
    assert "seguimiento" in grupos
    claves = {
        termino["clave"] for termino in grupos["seguimiento"]["terminos"]
    }
    assert {
        "seguimiento_calidad",
        "caso_calidad",
        "episodio_calidad",
        "verificacion_calidad",
        "verificacion_confirmado",
        "verificacion_discrepancia",
        "verificacion_pendiente",
        "verificacion_ambiguo",
        "verificacion_no_verificable",
        "resultado_observado",
        "reincidencia",
    } <= claves


def test_estados_de_estacion_estan_en_cobertura():
    grupos = {grupo["clave"]: grupo for grupo in glossary.grupos()}
    cobertura = {termino["clave"] for termino in grupos["cobertura"]["terminos"]}
    usuarios = {termino["clave"] for termino in grupos["usuarios"]["terminos"]}
    estados = {
        "estacion_observada",
        "estacion_sin_consultar",
        "estacion_sin_datos",
        "estacion_disponible_no_usada",
    }
    assert estados <= cobertura
    assert not estados & usuarios


def test_glosario_cobertura_de_picks_agrupada():
    grupos = {grupo["clave"]: grupo for grupo in glossary.grupos()}
    assert "picks" in grupos
    claves = {
        termino["clave"] for termino in grupos["picks"]["terminos"]
    }
    assert {
        "picks_faltantes",
        "sin_picar",
        "picada_no_usada",
        "senal_pendiente",
        "senal_clara",
        "sin_senal_clara",
        "cobertura_picks",
        "prioridad_picks",
        "radio_picks",
    } <= claves


def test_pagina_ayuda_vuelve_al_origen(client, login):
    login()
    respuesta = client.get(
        "/ayuda", query_string={"volver": "/admin/usuarios"}
    )
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'href="/admin/usuarios"' in html
    assert "Volver" in html
    assert "Volver a trabajos" not in html


def test_pagina_ayuda_rechaza_origen_inseguro(client, login):
    login()
    for valor in (
        "https://evil.example/x",
        "//evil.example/x",
        "/\\evil.example/x",
        "/ayuda?x=1",
    ):
        respuesta = client.get("/ayuda", query_string={"volver": valor})
        assert respuesta.status_code == 200
        html = respuesta.get_data(as_text=True)
        assert "evil.example" not in html
        assert "Volver a trabajos" in html


def test_panel_de_ayuda_conserva_la_pagina(client, login):
    login()
    respuesta = client.get("/admin/usuarios")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'href="/ayuda?volver=' in html
    assert "/ayuda?volver=/admin/usuarios" in html


def test_barra_de_ayuda_no_se_enlaza_a_si_misma(client, login):
    login()
    html = client.get("/ayuda").get_data(as_text=True)
    assert 'href="/ayuda?volver=' not in html


def test_revisiones_explica_etiquetas_de_tipo(client, login):
    login()
    html = client.get("/revisiones").get_data(as_text=True)

    assert "¿Qué significan los estados y las etiquetas?" in html
    assert "La solicitud revisa un evento de una fuente local" in html
    assert "La solicitud revisa un evento publicado en Eventquery" in html
    assert "La solicitud reúne eventos de solución local" in html
    assert "Agrupación por trabajo" in html
    assert "Activas: N" in html
    assert "Solo cerradas" in html
    assert "solicitudes visibles en estado" in html
    assert "Enviado" in html
    assert "Pendiente" in html
