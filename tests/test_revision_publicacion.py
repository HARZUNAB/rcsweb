"""Pruebas de la solicitud de revisión de un evento publicado."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from werkzeug.datastructures import MultiDict

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import Job, User, UserRole, nuevo_uuid
from app.services import indicios, review, review_reports
from app.services.workspace import crear_workspace


def test_notificar_desde_formulario_usa_valor_o_defecto():
    assert review.notificar_desde_formulario(None, True) is True
    assert review.notificar_desde_formulario("", False) is False
    assert review.notificar_desde_formulario("1", False) is True
    assert review.notificar_desde_formulario("0", True) is False


def test_copias_unicas_excluye_destinatario_y_duplicados():
    assert review.copias_unicas(
        [
            "Copia1@CSN.cl",
            "analista@csn.cl",
            "copia1@csn.cl",
            "copia2@csn.cl",
        ],
        excluir="ANALISTA@CSN.CL",
    ) == ["Copia1@CSN.cl", "copia2@csn.cl"]


def test_leer_notificacion_valida_copias_y_adjunto(app):
    primero = User(
        username="sup1",
        role="supervisor",
        email="sup1@csn.uchile.cl",
    )
    segundo = User(
        username="sup2",
        role="supervisor",
        email="sup2@csn.uchile.cl",
    )
    primero.set_password("secret")
    segundo.set_password("secret")
    db.session.add_all([primero, segundo])
    db.session.commit()

    form = MultiDict(
        {
            "adjuntar_pdf": "1",
            "agregar_copias": "1",
            "cc_1": str(primero.id),
            "cc_2": str(segundo.id),
        }
    )
    copias, adjuntar, error = review.leer_notificacion(form, True)
    assert error is None
    assert adjuntar is True
    assert copias == ["sup1@csn.uchile.cl", "sup2@csn.uchile.cl"]

    sin_copias = MultiDict({"adjuntar_pdf": "1"})
    assert review.leer_notificacion(sin_copias, True) == ([], True, None)

    sin_adjunto = MultiDict(
        {
            "agregar_copias": "1",
            "cc_1": str(primero.id),
            "cc_2": str(segundo.id),
        }
    )
    _copias, _adjuntar, error = review.leer_notificacion(sin_adjunto, True)
    assert "adjuntar el PDF" in error

    repetidas = MultiDict(
        {
            "adjuntar_pdf": "1",
            "agregar_copias": "1",
            "cc_1": str(primero.id),
            "cc_2": str(primero.id),
        }
    )
    _copias, _adjuntar, error = review.leer_notificacion(repetidas, True)
    assert "distintas" in error

    app.config["RCS_NOTIFICACION_COPIAS_OBLIGATORIAS"] = True
    _copias, _adjuntar, error = review.leer_notificacion(sin_copias, True)
    assert "direcciones de copia" in error

    assert review.leer_notificacion(MultiDict(), False) == ([], False, None)


def _job() -> Job:
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 11, 1, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status="done",
    )
    db.session.add(job)
    db.session.commit()
    return job


def _referencia() -> dict:
    return {
        "source_id": "eventquery",
        "event_id": "eventquery:000127",
        "source_event_id": "",
        "event_time": "2026-11-03 11:51:23",
        "latitude": -22.59,
        "longitude": -68.8,
        "depth_km": 42.0,
        "magnitude": 2.6,
        "magnitude_type": "MLv",
        "raw_index": 127,
        "raw": {"Referencia": "18 km al SE de Calama", "Percep.": "N"},
    }


def _cruce() -> dict:
    return {
        "version": indicios.VERSION_CRUCE,
        "huella": {},
        "parametros": indicios._parametros_cruce(),
        "extras": {"total": 0, "grupos": []},
        "sin_cruce": {
            "total": 1,
            "eventos": [
                {
                    "fila": 127,
                    "evento": "eventquery:000127",
                    "fecha": "2026-11-03 11:51:23",
                    "lat": -22.59,
                    "lon": -68.8,
                    "profundidad": 42.0,
                    "magnitud": 2.6,
                    "tipo_mag": "MLv",
                    "region": "18 km al SE de Calama",
                    "percibido": "N",
                    "candidato": {
                        "fuente": "seiscomp",
                        "etiqueta": "SeisComp",
                        "evento_local": "seiscomp:000280",
                        "fila_local": 280,
                        "fecha_local": "2026-11-03 11:51:19",
                        "lat": -22.63,
                        "lon": -68.69,
                        "profundidad": 82.9,
                        "magnitud": 2.5,
                        "tipo_mag": "MLv",
                        "analista": "tana",
                        "dt_seg": 4.0,
                        "dist_km": 12.4,
                        "clasificacion": "cercano",
                        "motivo_clasificacion": "Δprofundidad 40.9 km",
                    },
                    "diferencias": {
                        "lat": -0.04,
                        "lon": 0.113,
                        "profundidad": 40.9,
                        "magnitud": -0.1,
                    },
                    "criterio": {
                        "estricto": False,
                        "amplio": True,
                        "texto": (
                            "Fuera del cruce estricto (Δt 4.0 s > 3 s). "
                            "Dentro del criterio amplio."
                        ),
                    },
                    "motivo": "",
                }
            ],
        },
    }


def test_publicacion_muestra_formulario_y_encola(app, client, login, monkeypatch):
    job = _job()
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"), [_referencia()]
    )
    carpeta = workspace / "resultados" / "indicios"
    carpeta.mkdir(parents=True, exist_ok=True)
    datos_cruce = _cruce()
    datos_cruce["huella"] = indicios._huella_atribuciones(workspace)
    (carpeta / "cruce_eventquery.json").write_text(
        json.dumps(datos_cruce), encoding="utf-8"
    )
    analista = User(username="tana", role="analista", analyst_code="tana")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    respuesta = client.get(f"/jobs/{job.id}/paneles/publicacion/127")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Revisión de publicación" in html
    assert "seiscomp:000280" in html
    assert "Preparar solicitud" in html
    assert "Agregar a la bandeja" in html
    assert "Se generará un <strong>borrador</strong>" in html
    assert 'name="notificar"' not in html

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda clave, datos: estados.__setitem__(clave, dict(datos)),
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: None,
    )

    respuesta = client.post(
        f"/jobs/{job.id}/paneles/publicacion/127",
        data={
            "asignado": str(analista.id),
            "formato": "pdf",
            "nota": "Revisar la publicación",
        },
    )
    assert respuesta.status_code == 302
    estado = next(iter(estados.values()))
    assert estado["kind"] == "publicacion"
    assert estado["assigned_to_id"] == analista.id
    assert estado["fuente"] == "eventquery"
    assert "notificar" not in estado
    fila = estado["filas"][0]
    assert fila["evento"] == "eventquery:000127"
    assert fila["kind"] == "publicacion"
    assert fila["cruce"]["candidato"]["evento_local"] == "seiscomp:000280"


def _evento_local() -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": "seiscomp:000280",
        "source_event_id": "csn_prueba",
        "event_time": "2026-11-03 11:51:19",
        "latitude": -22.63,
        "longitude": -68.687,
        "depth_km": 82.9,
        "magnitude": 2.5,
        "magnitude_type": "MLv",
        "analyst": "tana",
        "raw_index": 280,
        "raw": {},
    }


def test_revision_local_muestra_formulario_y_encola(
    app, client, login, monkeypatch
):
    job = _job()
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"), [_evento_local()]
    )
    analista = User(username="tana2", role="analista", analyst_code="tana")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/revision-local",
        query_string={"fuente": "seiscomp", "evento": "seiscomp:000280"},
    )
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Revisión de solución local" in html
    assert "seiscomp:000280" in html
    assert "tana2" in html
    assert "Agregar a la bandeja" in html
    assert "Preparar solicitud" in html
    assert "Se generará un <strong>borrador</strong>" in html
    assert 'name="notificar"' not in html

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda clave, datos: estados.__setitem__(clave, dict(datos)),
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: None,
    )

    volver = f"/jobs/{job.id}/resultados/no_publicados/seiscomp/0"
    respuesta = client.post(
        f"/jobs/{job.id}/paneles/revision-local",
        data={
            "fuente": "seiscomp",
            "evento": "seiscomp:000280",
            "formato": "pdf",
            "nota": "Revisar",
            "volver": volver,
            "volver_etiqueta": "Volver al evento",
        },
    )
    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith(volver)
    estado = next(iter(estados.values()))
    assert estado["kind"] == "solucion"
    assert estado["assigned_to_id"] == analista.id
    assert "notificar" not in estado
    assert estado["filas"][0]["evento"] == "seiscomp:000280"
    assert estado["filas"][0]["kind"] == "solucion"


def test_revision_local_usa_atribucion_para_el_cruce(
    app, client, login, monkeypatch
):
    job = _job()
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"), [_evento_local()]
    )
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    (datos / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,"
        "lon_eventquery,prof_eventquery,mag_eventquery,"
        "tipo_mag_eventquery,percibido,fecha_local,lat_local,lon_local,"
        "prof_local,mag_local,tipo_mag_local,analista,dt_seg,dlat,dlon,"
        "dist_km,n_candidatos,fuente\n"
        "127,2026-11-03 11:51:23,-22.59,-68.8,42.0,2.6,MLv,N,"
        "2026-11-03 11:51:19,-22.63,-68.687,82.9,2.5,MLv,tana,"
        "4.0,-0.04,0.113,12.4,1,seiscomp\n",
        encoding="utf-8",
    )
    analista = User(username="tana2", role="analista", analyst_code="tana")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    respuesta = client.get(
        f"/jobs/{job.id}/paneles/revision-local",
        query_string={"fuente": "seiscomp", "evento": "seiscomp:000280"},
    )
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Cruce con Eventquery" in html
    assert "eventquery:000127" in html

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda clave, datos: estados.__setitem__(clave, dict(datos)),
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: None,
    )
    respuesta = client.post(
        f"/jobs/{job.id}/paneles/revision-local",
        data={
            "fuente": "seiscomp",
            "evento": "seiscomp:000280",
            "formato": "pdf",
            "nota": "Revisar",
        },
    )
    assert respuesta.status_code == 302
    fila = next(iter(estados.values()))["filas"][0]
    assert fila["cruce_eventquery"] == "con_cruce"
    candidato = fila["cruce"]["candidato"]
    assert candidato["evento_local"] == "eventquery:000127"
    assert candidato["fecha_local"] == "2026-11-03 11:51:23"
    assert candidato["dt_seg"] == 4.0
    assert candidato["dist_km"] == 12.4
    assert fila["cruce"]["diferencias"]["profundidad"] == 40.9
    assert fila["cruce"]["diferencias"]["magnitud"] == -0.1


class _FakeRedis:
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


def test_bandeja_agrupa_por_responsable_y_envia(
    app, client, login, monkeypatch
):
    from app.services import review_drafts

    job = _job()
    admin = User.query.filter_by(username="tester").one()
    primero = User(username="uno", role="analista", analyst_code="uno")
    primero.set_password("secret")
    segundo = User(username="dos", role="analista", analyst_code="dos")
    segundo.set_password("secret")
    db.session.add_all([primero, segundo])
    db.session.commit()
    fake = _FakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    with app.app_context():
        for evento, asignado, kind in (
            ("seiscomp:000001", primero.id, "solucion"),
            ("eventquery:000001", primero.id, "publicacion"),
            ("seiscomp:000002", segundo.id, "solucion"),
        ):
            review_drafts.agregar(
                job.id,
                admin.id,
                {
                    "fila": {
                        "fuente": (
                            "eventquery"
                            if kind == "publicacion"
                            else "seiscomp"
                        ),
                        "evento": evento,
                        "fecha_hora": "2026-11-03 11:51:23",
                        "analista": "ana",
                    },
                    "assigned_to_id": asignado,
                    "kind": kind,
                },
            )
    login()

    pagina = client.get(f"/jobs/{job.id}/paneles/bandeja")
    assert pagina.status_code == 200
    html = pagina.get_data(as_text=True)
    assert "Bandeja de revisión" in html
    assert "uno" in html and "dos" in html
    assert "3 eventos" in html
    assert html.count('<form method="post"') == html.count(
        'name="csrf_token"'
    )
    assert "Generar borradores" in html
    assert 'id="bandeja-enviar"' in html
    assert 'name="notificar"' not in html
    assert 'name="nota__seiscomp|seiscomp:000001"' in html
    assert 'name="nota__eventquery|eventquery:000001"' in html

    fragmento = client.get(
        f"/jobs/{job.id}/paneles/bandeja/fragmento"
    )
    assert fragmento.status_code == 200
    html_fragmento = fragmento.get_data(as_text=True)
    assert "<html" not in html_fragmento.lower()
    assert "Generar borradores" in html_fragmento

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda clave, datos: estados.__setitem__(clave, dict(datos)),
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: None,
    )
    respuesta = client.post(
        f"/jobs/{job.id}/paneles/bandeja/enviar",
        data={
            "formato": "pdf",
            "nota__seiscomp|seiscomp:000001": "Revisar solución uno",
            "nota__eventquery|eventquery:000001": "Revisar publicación",
            "nota__seiscomp|seiscomp:000002": "Revisar solución dos",
        },
    )
    assert respuesta.status_code == 302
    assert len(estados) == 2
    por_asignado = {estado["assigned_to_id"]: estado for estado in estados.values()}
    assert all("notificar" not in estado for estado in estados.values())
    assert len(por_asignado[primero.id]["filas"]) == 2
    assert por_asignado[primero.id]["kind"] == "mixta"
    assert "Evento seiscomp:000001: Revisar solución uno" in (
        por_asignado[primero.id]["nota"]
    )
    assert "Evento eventquery:000001: Revisar publicación" in (
        por_asignado[primero.id]["nota"]
    )
    assert "Evento seiscomp:000002" not in por_asignado[primero.id]["nota"]
    assert len(por_asignado[segundo.id]["filas"]) == 1
    assert por_asignado[segundo.id]["kind"] == "solucion"
    assert por_asignado[segundo.id]["nota"] == (
        "Evento seiscomp:000002: Revisar solución dos"
    )
    with app.app_context():
        items = review_drafts.listar(job.id, admin.id)
        assert len(items) == 3
        assert all(item.get("estado") == "enviando" for item in items)
        for report_id in estados:
            review_drafts.quitar_enviados(job.id, admin.id, report_id)
        assert review_drafts.listar(job.id, admin.id) == []


def test_publicacion_ampliada_sin_preseccion_y_nota(
    app, client, login, monkeypatch
):
    job = _job()
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000956",
                "source_event_id": "956",
                "event_time": "2026-11-24 20:28:18",
                "latitude": -32.59,
                "longitude": -71.22,
                "depth_km": 50.0,
                "magnitude": 3.5,
                "magnitude_type": "ML",
                "analyst": "",
                "raw_index": 956,
                "raw": {
                    "Referencia": "15.68 km al S de La Ligua",
                    "Percep.": "N",
                },
            }
        ],
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000957",
                "source_event_id": "957",
                "event_time": "2026-11-24 20:27:57",
                "latitude": -30.972,
                "longitude": -71.426,
                "depth_km": 49.7,
                "magnitude": 4.4,
                "magnitude_type": "MLv",
                "analyst": "tark",
                "raw_index": 957,
                "raw": {},
            }
        ],
    )
    carpeta = workspace / "datos"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,lon_eventquery,"
        "prof_eventquery,mag_eventquery,tipo_mag_eventquery,percibido,"
        "fecha_local,lat_local,lon_local,prof_local,mag_local,tipo_mag_local,"
        "analista,dt_seg,dlat,dlon,dist_km,n_candidatos,fuente\n"
        "955,2026-11-24 20:27:56,-30.980,-71.430,51.2,4.4,Mw,N,"
        "2026-11-24 20:27:57,-30.972,-71.426,49.7,4.4,MLv,tark,"
        "1.0,0.008,0.004,0.968,1,seiscomp\n",
        encoding="utf-8",
    )
    analista = User(username="tark", role="analista", analyst_code="tark")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()

    respuesta = client.get(f"/jobs/{job.id}/paneles/publicacion/956")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert "Posible relación" in html
    assert "Seleccione un responsable" in html
    assert "sugerido por la posible relación" in html
    assert "Ya atribuido a eventquery:000955" in html
    assert "Posible relación con el evento local" in html
    assert "fases mezcladas" not in html
    assert f'<option value="{analista.id}"' in html
    assert f'<option value="{analista.id}" selected' not in html

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda clave, datos: estados.__setitem__(clave, dict(datos)),
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: None,
    )

    sin_responsable = client.post(
        f"/jobs/{job.id}/paneles/publicacion/956",
        data={"formato": "pdf", "nota": "Revisar posible relación"},
        follow_redirects=True,
    )
    assert sin_responsable.status_code == 400
    assert "Seleccione un responsable" in sin_responsable.get_data(as_text=True)
    assert not estados

    respuesta = client.post(
        f"/jobs/{job.id}/paneles/publicacion/956",
        data={
            "asignado": str(analista.id),
            "formato": "pdf",
            "nota": "Revisar posible relación",
        },
    )
    assert respuesta.status_code == 302
    estado = next(iter(estados.values()))
    assert estado["assigned_to_id"] == analista.id
    assert estado["nota"] == "Revisar posible relación"


def test_usuarios_respondedores_excluye_admin_puro(app):
    analista = User(username="resp-analista", role="analista")
    supervisor = User(username="resp-supervisor", role="supervisor")
    admin_analista = User(username="resp-admin-analista", role="admin")
    inactivo = User(username="resp-inactivo", role="analista", active=False)
    observador = User(username="resp-observador", role="observador")
    for usuario in (analista, supervisor, admin_analista, inactivo, observador):
        usuario.set_password("secret")
    db.session.add_all([analista, supervisor, admin_analista, inactivo, observador])
    db.session.flush()
    db.session.add(
        UserRole(user_id=admin_analista.id, role="analista")
    )
    db.session.commit()

    nombres = {
        usuario.username for usuario in review.usuarios_respondedores()
    }

    assert "resp-analista" in nombres
    assert "resp-supervisor" in nombres
    assert "resp-admin-analista" in nombres
    assert "tester" not in nombres
    assert "resp-inactivo" not in nombres
    assert "resp-observador" not in nombres


def test_publicacion_sin_candidato_permite_asignar_analista(
    app, client, login, monkeypatch
):
    job = _job()
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"), [_referencia()]
    )
    analista = User(
        username="asignable", role="analista", analyst_code="asignable"
    )
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    login()
    admin = User.query.filter_by(username="tester").one()

    html = client.get(f"/jobs/{job.id}/paneles/publicacion/127").get_data(
        as_text=True
    )
    assert "Seleccione un responsable" in html
    assert f'<option value="{analista.id}"' in html
    assert f'<option value="{admin.id}"' not in html

    estados = {}
    monkeypatch.setattr(
        review_reports,
        "guardar_estado",
        lambda clave, datos: estados.__setitem__(clave, dict(datos)),
    )
    monkeypatch.setattr(
        "tasks.reports.generar_informe_revision.delay",
        lambda report_id: None,
    )

    rechazo = client.post(
        f"/jobs/{job.id}/paneles/publicacion/127",
        data={"asignado": str(admin.id), "formato": "pdf"},
    )
    assert rechazo.status_code == 400
    assert not estados

    respuesta = client.post(
        f"/jobs/{job.id}/paneles/publicacion/127",
        data={"asignado": str(analista.id), "formato": "pdf"},
    )
    assert respuesta.status_code == 302
    estado = next(iter(estados.values()))
    assert estado["assigned_to_id"] == analista.id
