"""Pruebas de solicitudes SSH y creación del trabajo."""

from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.extensions import db
from app.models import (
    AuditLog,
    CatalogRequest,
    CatalogRequestFile,
    Job,
    User,
    nuevo_uuid,
)
from app.services import acquisition
from app.services.acquisition import (
    ejecutar_solicitud,
    preparar_workspace,
    reconciliar_solicitudes_estancadas,
)
from app.services.workspace import ruta_solicitud

SAMPLES = __import__("pathlib").Path(__file__).resolve().parent.parent / "samples"
INICIO = "20261001000000"
FIN = "20261031235959"


def _input(html: str, nombre: str) -> str:
    return re.search(f'<input[^>]*name="{nombre}"[^>]*>', html).group(0)


def _radios(html: str) -> list[str]:
    return re.findall(r'<input[^>]*name="primary_source"[^>]*>', html)


def _solicitud(
    app,
    status="queued",
    fuentes=("eventquery", "seisan"),
    principal=None,
    radio=None,
    creador_id=None,
):
    if creador_id is None:
        creador_id = db.session.execute(
            db.select(User.id).filter_by(username="tester")
        ).scalar_one()
    solicitud = CatalogRequest(
        id=nuevo_uuid(),
        mode="ssh",
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status=status,
        primary_source=principal,
        station_radius_km=radio,
        server="10.54.217.9",
        remote_user="sysopr",
        requested_by_id=creador_id,
    )
    db.session.add(solicitud)
    db.session.commit()
    db.session.add_all(
        [
            CatalogRequestFile(
                request_id=solicitud.id,
                kind=kind,
                format=kind,
                status="pending",
            )
            for kind in fuentes
        ]
    )
    db.session.commit()
    preparar_workspace(solicitud.id)
    return solicitud


def _traer_catalogos_falso(eventquery_valido=True):
    class Conexion:
        def __init__(self, password, log=None):
            self.password = password
            self.log = log

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def verificar_conexion(conexion, log=None, progreso=None):
        if progreso:
            progreso(1.0)

    def traer_seisan(inicio, fin, conexion, cwd=".", log=None, progreso=None, forzar=False):
        assert forzar is True
        destino = __import__("pathlib").Path(cwd) / f"select_{inicio}_{fin}.out"
        shutil.copy2(SAMPLES / "select.out", destino)
        if progreso:
            progreso(1.0)
        return str(destino)

    def traer_eventquery(inicio, fin, conexion, cwd=".", log=None, progreso=None, forzar=False):
        assert forzar is True
        destino = __import__("pathlib").Path(cwd) / f"eventquery_{inicio}_{fin}.csv"
        if eventquery_valido:
            shutil.copy2(
                SAMPLES / "eventquery_20261001000000_20261031235959.csv",
                destino,
            )
        else:
            destino.write_text("a,b\n1,2\n", encoding="utf-8")
        if progreso:
            progreso(1.0)
        return str(destino)

    return SimpleNamespace(
        IP_REMOTA="10.54.217.9",
        USUARIO_REMOTO="sysopr",
        Conexion=Conexion,
        verificar_conexion=verificar_conexion,
        traer_seisan=traer_seisan,
        traer_eventquery=traer_eventquery,
    )


def test_nueva_solicitud_encola(client, login, monkeypatch):
    login()
    llamadas = []
    monkeypatch.setattr(
        "app.blueprints.solicitudes.encolar_solicitud",
        lambda request_id, password: llamadas.append((request_id, password)),
    )

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "01/10/2026",
            "period_end": "31/10/2026",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
            "incluir_seisan": "y",
            "primary_source": "seisan",
        },
    )

    assert respuesta.status_code == 302
    solicitud = db.session.execute(db.select(CatalogRequest)).scalar_one()
    assert solicitud.status == "queued"
    assert solicitud.server == "10.54.217.9"
    assert solicitud.remote_user == "sysopr"
    assert solicitud.primary_source == "seisan"
    assert solicitud.station_radius_km is None
    assert {archivo.kind for archivo in solicitud.files} == {"eventquery", "seisan"}
    assert llamadas == [(solicitud.id, "secreto")]
    assert (
        db.session.execute(db.select(AuditLog).filter_by(action="catalog.request"))
        .scalar_one()
        .entity
        == solicitud.id
    )


def test_log_de_solicitud_oculta_comandos_de_transporte(app, tmp_path):
    from app.services.acquisition import _Log

    log = _Log(tmp_path / "fetch.log")
    log.escribir("$ ssh sysopr@host 'echo OK'")
    log.escribir("$ scp archivo host:tmp/archivo")
    log.escribir("Warning: Permanently added 'host' to the list of known hosts.")
    log.escribir("[+] Conexión establecida con el servidor.")

    texto = (tmp_path / "fetch.log").read_text(encoding="utf-8")
    assert "ssh" not in texto
    assert "scp" not in texto
    assert "Conexión establecida" in texto


def test_envolver_locale_remoto():
    from app.services.acquisition import _envolver_locale_remoto

    class Conexion:
        def __init__(self):
            self.comandos = []

        def ssh_login(self, comando):
            self.comandos.append(comando)

    conexion = Conexion()
    _envolver_locale_remoto(conexion)
    conexion.ssh_login("echo OK")

    comando = conexion.comandos[0]
    assert "locale charmap" in comando
    assert "export LC_ALL" in comando
    assert comando.endswith("echo OK")


def test_envolver_locale_sin_ssh_login():
    from app.services.acquisition import _envolver_locale_remoto

    class SinSSH:
        pass

    _envolver_locale_remoto(SinSSH())


def test_solicitud_no_ofrece_subida_manual(client, login):
    login()

    html = client.get("/solicitudes/nueva").get_data(as_text=True)

    assert "Nuevo trabajo" in html
    assert "Subir catálogos" not in html
    assert "/jobs/new/subir" not in html


def test_nueva_por_defecto_sin_seiscomp(client, login, monkeypatch):
    login()
    monkeypatch.setattr("app.blueprints.solicitudes.seiscomp_configurada", lambda: False)

    html = client.get("/solicitudes/nueva").get_data(as_text=True)

    assert "checked" in _input(html, "incluir_seisan")
    assert "checked" not in _input(html, "incluir_seiscomp")
    assert 'value="400"' in _input(html, "radio_km")
    assert "data-datepicker" in _input(html, "period_start")
    assert 'placeholder="dd/mm/aaaa"' in _input(html, "period_start")
    assert "flatpickr.min.js" in html
    marcado = [radio for radio in _radios(html) if "checked" in radio]
    assert len(marcado) == 1
    assert 'value="seisan"' in marcado[0]


def test_nueva_por_defecto_elige_seiscomp_si_esta_configurado(client, login, monkeypatch):
    login()
    monkeypatch.setattr("app.blueprints.solicitudes.seiscomp_configurada", lambda: True)

    html = client.get("/solicitudes/nueva").get_data(as_text=True)

    assert "checked" in _input(html, "incluir_seiscomp")
    assert "checked" in _input(html, "incluir_seisan")
    marcado = [radio for radio in _radios(html) if "checked" in radio]
    assert len(marcado) == 1
    assert 'value="seiscomp"' in marcado[0]


def test_nueva_solicitud_exige_fuente_local(client, login):
    login()

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "2026-10-01",
            "period_end": "2026-10-31",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
        },
    )

    assert respuesta.status_code == 200
    assert "Seleccione al menos una fuente local" in respuesta.get_data(as_text=True)
    assert db.session.execute(db.select(CatalogRequest)).scalar_one_or_none() is None


def test_nueva_solicitud_principal_debe_estar_incluida(client, login):
    login()

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "01/10/2026",
            "period_end": "31/10/2026",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
            "incluir_seisan": "y",
            "primary_source": "seiscomp",
        },
    )

    assert respuesta.status_code == 200
    assert "La fuente principal debe estar entre las fuentes incluidas." in (
        respuesta.get_data(as_text=True)
    )
    assert db.session.execute(db.select(CatalogRequest)).scalar_one_or_none() is None


def test_nueva_solicitud_fecha_invalida(client, login):
    login()

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "31/02/2026",
            "period_end": "01/03/2026",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
            "incluir_seisan": "y",
            "primary_source": "seisan",
        },
    )

    assert respuesta.status_code == 200
    assert "Formato de fecha inválido" in respuesta.get_data(as_text=True)
    assert db.session.execute(db.select(CatalogRequest)).scalar_one_or_none() is None


def test_nueva_solicitud_con_seiscomp(client, login, monkeypatch):
    login()
    monkeypatch.setattr("app.services.seiscomp.configurada", lambda: True)
    llamadas = []
    monkeypatch.setattr(
        "app.blueprints.solicitudes.encolar_solicitud",
        lambda request_id, password: llamadas.append((request_id, password)),
    )

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "2026-10-01",
            "period_end": "2026-10-31",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
            "incluir_seiscomp": "y",
            "radio_km": "600",
            "primary_source": "seiscomp",
        },
    )

    assert respuesta.status_code == 302
    solicitud = db.session.execute(db.select(CatalogRequest)).scalar_one()
    assert solicitud.primary_source == "seiscomp"
    assert solicitud.station_radius_km == 600
    assert {archivo.kind for archivo in solicitud.files} == {"eventquery", "seiscomp"}
    assert llamadas == [(solicitud.id, "secreto")]


def test_nueva_solicitud_con_seiscomp_exige_radio(client, login, monkeypatch):
    login()
    monkeypatch.setattr("app.services.seiscomp.configurada", lambda: True)
    monkeypatch.setattr("app.blueprints.solicitudes.encolar_solicitud", lambda *_: None)

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "2026-10-01",
            "period_end": "2026-10-31",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
            "incluir_seiscomp": "y",
            "radio_km": "0",
            "primary_source": "seiscomp",
        },
    )

    assert respuesta.status_code == 200
    assert "El radio debe ser mayor que cero" in respuesta.get_data(as_text=True)
    assert db.session.execute(db.select(CatalogRequest)).scalar_one_or_none() is None


def test_probar_seiscomp_sin_configuracion(client, login, monkeypatch):
    login()
    monkeypatch.setattr(
        "app.blueprints.solicitudes.probar_conexion",
        lambda: {
            "ok": False,
            "error": "Faltan SEISCOMP_DB_HOST/USER/PASSWORD.",
            "bases": [],
        },
    )

    respuesta = client.post("/solicitudes/probar-seiscomp", follow_redirects=True)

    assert respuesta.status_code == 200
    assert "Faltan SEISCOMP_DB_HOST/USER/PASSWORD" in respuesta.get_data(as_text=True)


def test_probar_seiscomp_ok_no_muestra_bases(client, login, monkeypatch):
    login()
    monkeypatch.setattr(
        "app.blueprints.solicitudes.probar_conexion",
        lambda: {"ok": True, "error": None, "bases": ["seiscomp", "seiscomp2"]},
    )

    respuesta = client.post("/solicitudes/probar-seiscomp", follow_redirects=True)
    html = respuesta.get_data(as_text=True)

    assert "Conexión SeisComp OK." in html
    assert "Bases:" not in html
    assert "seiscomp2" not in html


def test_solicitud_no_muestra_jerga_de_transporte(client, login):
    login()

    html = client.get("/solicitudes/nueva").get_data(as_text=True)

    assert "SSH" not in html
    assert "SCP" not in html


def test_lista_y_detalle(client, login, app):
    login()
    solicitud = _solicitud(app)

    respuesta = client.get(f"/solicitudes/{solicitud.id}")
    assert respuesta.status_code == 200
    assert "10.54.217.9" in respuesta.get_data(as_text=True)


def test_detalle_muestra_indicador_de_descarga(client, login, app):
    login()
    solicitud = _solicitud(app, status="running")
    archivo = solicitud.files[0]
    archivo.status = "downloading"
    archivo.progress = 42
    db.session.commit()

    html = client.get(f"/solicitudes/{solicitud.id}").get_data(as_text=True)
    assert "estado-trabajando" in html
    assert "spinner-border" in html
    assert "Descargando" in html
    assert 'class="solicitud-tiempo"' in html
    assert "data-solicitud-inicio=" in html
    assert "Progreso" in html
    assert "42%" in html
    assert "col-12 col-lg-8" in html
    assert "col-12 col-lg-4" in html
    assert 'class="log-panel mb-0"' in html


def test_detalle_muestra_sin_datos_para_catalogo_vacio(
    client, login, app
):
    login()
    solicitud = _solicitud(app, status="done", fuentes=("eventquery", "seisan"))
    archivo = next(
        item for item in solicitud.files if item.kind == "seisan"
    )
    archivo.status = "empty"
    archivo.progress = 100
    archivo.message = "El select de Seisan no trajo eventos en el período."
    db.session.commit()

    html = client.get(f"/solicitudes/{solicitud.id}").get_data(as_text=True)

    assert "Sin datos" in html
    assert "bg-warning" in html
    assert "El select de Seisan no trajo eventos" in html


def test_ejecutar_solicitud_crea_job(app, monkeypatch):
    solicitud = _solicitud(app)
    solicitud.job_deleted_at = datetime.now(UTC)
    db.session.commit()
    encolados = []
    monkeypatch.setattr(
        "app.services.acquisition._cargar_traer_catalogos",
        lambda: _traer_catalogos_falso(True),
    )
    monkeypatch.setattr(
        "app.services.acquisition.encolar_trabajo",
        lambda job_id: encolados.append(job_id),
    )

    resultado = ejecutar_solicitud(solicitud.id, "secreto")

    assert resultado["estado"] == "done"
    db.session.expire_all()
    solicitud = db.session.get(CatalogRequest, solicitud.id)
    assert solicitud.status == "done"
    assert solicitud.progress == 100
    assert solicitud.job_deleted_at is None
    job = db.session.execute(db.select(Job)).scalar_one()
    assert job.origin == "ssh"
    assert job.catalog_request_id == solicitud.id
    fuentes = {source.kind: source for source in job.sources}
    assert set(fuentes) == {"eventquery", "seisan"}
    assert fuentes["seisan"].alias == "Seisan"
    assert {archivo.kind for archivo in job.files} == {"eventquery", "seisan"}
    assert encolados == [job.id]


def test_ejecutar_solicitud_invalida_no_crea_job(app, monkeypatch):
    solicitud = _solicitud(app)
    monkeypatch.setattr(
        "app.services.acquisition._cargar_traer_catalogos",
        lambda: _traer_catalogos_falso(False),
    )
    monkeypatch.setattr("app.services.acquisition.encolar_trabajo", lambda _id: None)

    resultado = ejecutar_solicitud(solicitud.id, "secreto")

    assert resultado["estado"] == "failed"
    db.session.expire_all()
    solicitud = db.session.get(CatalogRequest, solicitud.id)
    assert solicitud.status == "failed"
    assert db.session.execute(db.select(Job)).scalar_one_or_none() is None


def test_lista_solicitudes_identifica_creador(app, client, login):
    maria = User(username="maria", role="analista")
    maria.set_password("secret")
    db.session.add(maria)
    db.session.commit()
    _solicitud(app)
    propia = _solicitud(app, creador_id=maria.id)
    login()

    detalle = client.get(f"/solicitudes/{propia.id}").get_data(as_text=True)
    assert "solicitada por" in detalle
    assert "maria" in detalle


def test_supervisor_identifica_creador_de_solicitud(app, client):
    supervisor = User(username="supervisora", role="supervisor")
    supervisor.set_password("secret")
    db.session.add(supervisor)
    db.session.commit()
    solicitud = _solicitud(app, creador_id=supervisor.id)
    client.post(
        "/login",
        data={"username": "supervisora", "password": "secret"},
    )

    detalle = client.get(f"/solicitudes/{solicitud.id}").get_data(as_text=True)

    assert "solicitada por" in detalle
    assert "supervisora" in detalle


def test_detalle_solicitud_sin_creador_muestra_guion(app, client, login):
    solicitud = CatalogRequest(
        id=nuevo_uuid(),
        mode="ssh",
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status="done",
        server="10.54.217.9",
        remote_user="sysopr",
        requested_by_id=None,
    )
    db.session.add(solicitud)
    db.session.commit()
    preparar_workspace(solicitud.id)
    login()

    detalle = client.get(f"/solicitudes/{solicitud.id}").get_data(as_text=True)

    assert "solicitada por" in detalle
    assert "—" in detalle


def _exportar_seiscomp_falso(error=None):
    def exportar(inicio, fin, salida, radio_km=400, log=None, log_detalle=None, progreso=None):
        if error:
            raise RuntimeError(error)
        shutil.copy2(
            SAMPLES / "seiscomp_20261001000000_20261031235959.csv",
            salida,
        )
        if progreso:
            progreso(1.0)
        return salida

    return exportar


def test_ejecutar_solicitud_exporta_seiscomp(app, monkeypatch):
    solicitud = _solicitud(
        app,
        fuentes=("eventquery", "seiscomp"),
        principal="seiscomp",
        radio=250,
    )
    encolados = []
    monkeypatch.setattr(
        "app.services.acquisition._cargar_traer_catalogos",
        lambda: _traer_catalogos_falso(True),
    )
    monkeypatch.setattr(
        "app.services.acquisition.encolar_trabajo",
        lambda job_id: encolados.append(job_id),
    )
    llamado = {}

    def exportar(inicio, fin, salida, radio_km=400, log=None, log_detalle=None, progreso=None):
        llamado["inicio"] = inicio
        llamado["fin"] = fin
        llamado["radio_km"] = radio_km
        return _exportar_seiscomp_falso()(
            inicio,
            fin,
            salida,
            radio_km=radio_km,
            log=log,
            log_detalle=log_detalle,
            progreso=progreso,
        )

    monkeypatch.setattr("app.services.seiscomp.exportar_ventana", exportar)

    resultado = ejecutar_solicitud(solicitud.id, "secreto")

    assert resultado["estado"] == "done"
    db.session.expire_all()
    job = db.session.execute(db.select(Job)).scalar_one()
    fuentes = {source.kind: source for source in job.sources}
    assert set(fuentes) == {"eventquery", "seiscomp"}
    assert fuentes["seiscomp"].role == "local_principal"
    assert fuentes["seiscomp"].alias == "SeisComp"
    assert fuentes["eventquery"].role == "referencia"
    assert job.station_radius_km == 250
    assert {archivo.kind for archivo in job.files} == {"eventquery", "seiscomp"}
    assert llamado == {"inicio": INICIO, "fin": FIN, "radio_km": 250}
    assert encolados == [job.id]


def test_ejecutar_solicitud_seiscomp_falla_no_crea_job(app, monkeypatch):
    solicitud = _solicitud(
        app,
        fuentes=("eventquery", "seiscomp"),
        principal="seiscomp",
    )
    monkeypatch.setattr(
        "app.services.acquisition._cargar_traer_catalogos",
        lambda: _traer_catalogos_falso(True),
    )
    monkeypatch.setattr("app.services.acquisition.encolar_trabajo", lambda _id: None)
    monkeypatch.setattr(
        "app.services.seiscomp.exportar_ventana",
        _exportar_seiscomp_falso("sin conexión a SeisComp"),
    )

    resultado = ejecutar_solicitud(solicitud.id, "secreto")

    assert resultado["estado"] == "failed"
    db.session.expire_all()
    solicitud = db.session.get(CatalogRequest, solicitud.id)
    assert solicitud.status == "failed"
    assert "sin conexión a SeisComp" in solicitud.error
    assert db.session.execute(db.select(Job)).scalar_one_or_none() is None


def test_reintentar_resetea_y_encola(client, login, app, monkeypatch):
    login()
    solicitud = _solicitud(app, status="failed")
    for archivo in solicitud.files:
        archivo.status = "error"
        archivo.message = "falló"
    db.session.commit()
    llamadas = []
    monkeypatch.setattr(
        "app.blueprints.solicitudes.encolar_solicitud",
        lambda request_id, password: llamadas.append((request_id, password)),
    )

    respuesta = client.post(
        f"/solicitudes/{solicitud.id}/reintentar",
        data={"password": "secreto"},
    )

    assert respuesta.status_code == 302
    db.session.expire_all()
    solicitud = db.session.get(CatalogRequest, solicitud.id)
    assert solicitud.status == "queued"
    assert all(archivo.status == "pending" for archivo in solicitud.files)
    assert llamadas == [(solicitud.id, "secreto")]


def test_reintentar_solo_creador_o_admin(client, app, monkeypatch):
    normal = User(username="normal", role="analista")
    normal.set_password("clave")
    db.session.add(normal)
    db.session.commit()
    solicitud = _solicitud(app, status="failed")
    monkeypatch.setattr("app.blueprints.solicitudes.encolar_solicitud", lambda *_: None)

    client.post("/login", data={"username": "normal", "password": "clave"})
    respuesta = client.post(f"/solicitudes/{solicitud.id}/reintentar", data={"password": "x"})

    assert respuesta.status_code == 403


def test_progreso_por_archivo_actualiza_el_total(app):
    solicitud = _solicitud(app, status="running", fuentes=("eventquery", "seisan"))
    archivos = {archivo.kind: archivo for archivo in solicitud.files}
    solicitud.progress = 5

    acquisition._progreso_archivo(
        solicitud, archivos["eventquery"], 0.5
    )

    assert archivos["eventquery"].progress == 50
    assert archivos["seisan"].progress == 0
    assert solicitud.progress >= 25


def test_progreso_por_archivo_no_retrocede(app):
    solicitud = _solicitud(app, status="running", fuentes=("eventquery", "seisan"))
    archivo = next(a for a in solicitud.files if a.kind == "eventquery")
    archivo.progress = 70

    acquisition._progreso_archivo(solicitud, archivo, 0.2)

    assert archivo.progress == 70


def test_reintentar_limpia_el_progreso(app):
    solicitud = _solicitud(app, status="failed", fuentes=("eventquery", "seisan"))
    for archivo in solicitud.files:
        archivo.progress = 70
    db.session.commit()

    acquisition.reintentar_solicitud(solicitud.id, "secreto")

    assert all(archivo.progress == 0 for archivo in solicitud.files)


def test_nueva_preselecciona_todos_y_central(client, login, monkeypatch):
    monkeypatch.setattr(
        "app.blueprints.solicitudes.seiscomp_configurada", lambda: True
    )
    monkeypatch.setattr(
        "app.domain.catalogs.adapters.central.Adaptador.disponibilidad",
        lambda self, usuario=None: {
            "desde": datetime(1982, 9, 18, tzinfo=UTC),
            "hasta": datetime(2025, 3, 31, tzinfo=UTC),
        },
    )
    login()

    html = client.get("/solicitudes/nueva").get_data(as_text=True)

    assert "checked" in _input(html, "incluir_seiscomp")
    assert "checked" in _input(html, "incluir_seisan")
    assert "checked" in _input(html, "incluir_central")
    assert 'value="SeisComp"' in html
    assert 'value="Seisan"' in html
    assert 'value="Central"' in html
    assert "Solicitar y crear trabajo" in html
    assert "/jobs/new/subir" not in html
    assert "Rango disponible en la base" in html
    assert "18/09/1982" in html
    assert "31/03/2025" in html


def test_nueva_solicitud_guarda_fuente_directa(client, login, monkeypatch):
    monkeypatch.setattr(
        "app.blueprints.solicitudes.seiscomp_configurada", lambda: True
    )
    monkeypatch.setattr(
        "app.domain.catalogs.adapters.central.Adaptador.validar_periodo",
        lambda self, job, rango=None: {
            "codigo": "central",
            "ok": True,
            "errores": [],
            "advertencias": [],
            "eventos": 10,
            "desde": None,
            "hasta": None,
        },
    )
    monkeypatch.setattr(
        "app.blueprints.solicitudes.encolar_solicitud", lambda *_: None
    )
    login()

    respuesta = client.post(
        "/solicitudes/nueva",
        data={
            "period_start": "2026-10-01",
            "period_end": "2026-10-31",
            "server": "10.54.217.9",
            "remote_user": "sysopr",
            "password": "secreto",
            "incluir_seiscomp": "y",
            "incluir_central": "y",
            "primary_source": "seiscomp",
            "alias_seiscomp": "SeisComp octubre",
            "alias_central": "Central octubre",
        },
    )

    assert respuesta.status_code == 302
    solicitud = db.session.execute(db.select(CatalogRequest)).scalar_one()
    assert solicitud.direct_sources == [
        {
            "id": "central",
            "alias": "Central octubre",
            "format": "local_db",
        }
    ]
    assert {archivo.kind for archivo in solicitud.files} == {
        "eventquery",
        "seiscomp",
    }


def test_ejecutar_solicitud_incluye_fuente_directa(app, monkeypatch):
    solicitud = _solicitud(app)
    solicitud.direct_sources = [
        {"id": "central", "alias": "Central", "format": "local_db"}
    ]
    solicitud.primary_source = "central"
    db.session.commit()
    encolados = []
    monkeypatch.setattr(
        "app.services.acquisition._cargar_traer_catalogos",
        lambda: _traer_catalogos_falso(True),
    )
    monkeypatch.setattr(
        "app.services.acquisition.encolar_trabajo",
        lambda job_id: encolados.append(job_id),
    )

    resultado = ejecutar_solicitud(solicitud.id, "secreto")

    assert resultado["estado"] == "done"
    job = db.session.execute(db.select(Job)).scalar_one()
    fuentes = {source.kind: source for source in job.sources}
    assert "central" in fuentes
    assert fuentes["central"].format == "local_db"
    assert fuentes["central"].role == "local_principal"
    assert "tensores" in fuentes["central"].capacidades
    assert encolados == [job.id]


def test_reconciliar_solicitudes_estancadas(app):
    vieja = _solicitud(app, status="queued")
    vieja.created_at = datetime.now(UTC) - timedelta(hours=3)
    reciente = _solicitud(app, status="queued")
    terminada = _solicitud(app, status="done")
    db.session.commit()

    total = reconciliar_solicitudes_estancadas()

    assert total == 1
    db.session.expire_all()
    vieja = db.session.get(CatalogRequest, vieja.id)
    assert vieja.status == "failed"
    assert vieja.current_step == "Interrumpida"
    assert "no hay una descarga activa" in (vieja.error or "")
    assert db.session.get(CatalogRequest, reciente.id).status == "queued"
    assert db.session.get(CatalogRequest, terminada.id).status == "done"


def test_cli_reconcile_requests(app):
    solicitud = _solicitud(app, status="running")
    solicitud.created_at = datetime.now(UTC) - timedelta(hours=5)
    db.session.commit()

    resultado = app.test_cli_runner().invoke(args=["reconcile-requests"])

    assert resultado.exit_code == 0
    assert "1" in resultado.output
    db.session.expire_all()
    assert db.session.get(CatalogRequest, solicitud.id).status == "failed"


def test_eliminar_solicitud_sin_trabajo(app, client, login):
    solicitud = _solicitud(app, status="failed")
    workspace = ruta_solicitud(solicitud.id)
    assert workspace.exists()
    login()

    respuesta = client.post(f"/solicitudes/{solicitud.id}/eliminar")

    assert respuesta.status_code == 302
    assert db.session.get(CatalogRequest, solicitud.id) is None
    assert not workspace.exists()
    registro = db.session.execute(
        db.select(AuditLog).filter_by(action="catalog.delete")
    ).scalar_one()
    assert registro.entity == solicitud.id


def test_eliminar_solicitud_con_trabajo_no_borra(app, client, login):
    solicitud = _solicitud(app, status="done")
    job = Job(
        id=nuevo_uuid(),
        period_start=datetime(2026, 10, 1, tzinfo=UTC),
        period_end=datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        status="done",
        catalog_request_id=solicitud.id,
    )
    db.session.add(job)
    db.session.commit()
    login()

    respuesta = client.post(f"/solicitudes/{solicitud.id}/eliminar")

    assert respuesta.status_code == 302
    assert db.session.get(CatalogRequest, solicitud.id) is not None


def test_eliminar_solicitud_activa_no_borra(app, client, login):
    solicitud = _solicitud(app, status="queued")
    login()

    respuesta = client.post(f"/solicitudes/{solicitud.id}/eliminar")

    assert respuesta.status_code == 302
    assert db.session.get(CatalogRequest, solicitud.id) is not None


def test_analista_no_elimina_solicitud(app, client):
    analista = User(username="analista_elimina", role="analista")
    analista.set_password("secret")
    db.session.add(analista)
    db.session.commit()
    solicitud = _solicitud(
        app, status="failed", creador_id=analista.id
    )
    client.post(
        "/login",
        data={"username": "analista_elimina", "password": "secret"},
    )

    respuesta = client.post(f"/solicitudes/{solicitud.id}/eliminar")

    assert respuesta.status_code == 403
    assert db.session.get(CatalogRequest, solicitud.id) is not None
