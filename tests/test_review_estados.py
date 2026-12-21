"""Pruebas del estado de revisión unificado por evento."""

from __future__ import annotations

import json
from datetime import UTC, datetime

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
from app.services import review, review_drafts
from app.services.workspace import crear_workspace


class FakeRedis:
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
    return job


def _usuarios():
    admin = User.query.filter_by(username="tester").first()
    otro = User(username="otro", role="analista", analyst_code="otro")
    otro.set_password("secret")
    db.session.add(otro)
    db.session.commit()
    return admin, otro


def _solicitud(
    job,
    admin,
    analista,
    evento,
    estado,
    *,
    source_id="seiscomp",
    fila=None,
    event_time="2026-10-01 00:00:00",
    latitude=-30.0,
    longitude=-71.0,
    depth_km=None,
    magnitude=None,
    fila_catalogo=0,
):
    solicitud = ReviewRequest(
        job_id=job.id,
        source_id=source_id,
        created_by_id=admin.id,
        assigned_to_id=analista.id,
        status=estado,
        notified_at=utcnow(),
        report_format="pdf",
    )
    db.session.add(solicitud)
    db.session.flush()
    db.session.add(
        ReviewRequestEvent(
            request_id=solicitud.id,
            source_id=source_id,
            event_id=evento,
            source_event_id=evento,
            fila_catalogo=fila_catalogo,
            event_time=event_time,
            latitude=latitude,
            longitude=longitude,
            depth_km=depth_km,
            magnitude=magnitude,
            fila=fila,
        )
    )
    db.session.commit()
    return solicitud


def _bandeja(
    monkeypatch,
    job,
    usuario,
    evento,
    estado="pendiente",
    fake=None,
    *,
    fuente="seiscomp",
    fila_extra=None,
):
    fake = fake or FakeRedis()
    monkeypatch.setattr(review_drafts, "_redis", lambda: fake)
    fila = {
        "fuente": fuente,
        "evento": evento,
        "fecha_hora": "2026-10-02 00:00:00",
        "latitud": -31.0,
        "longitud": -72.0,
    }
    if fila_extra:
        fila.update(fila_extra)
    review_drafts.agregar(
        job.id,
        usuario.id,
        {
            "fila": fila,
            "assigned_to_id": usuario.id,
            "kind": "solucion",
            "estado": estado,
        },
    )
    return fake


def _preparar_atribucion(job: Job) -> None:
    workspace = crear_workspace(job.id)
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000293",
                "source_event_id": "",
                "raw_index": 293,
                "event_time": "2026-12-09 00:27:48",
                "latitude": -18.0,
                "longitude": -69.06,
                "depth_km": 85.0,
                "magnitude": 2.8,
                "magnitude_type": "MLv",
                "analyst": "",
            }
        ],
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"),
        [
            {
                "source_id": "seiscomp",
                "event_id": "seiscomp:000718",
                "source_event_id": "csn_sc62026ybalw",
                "raw_index": 718,
                "event_time": "2026-12-09 00:27:48",
                "latitude": -17.996,
                "longitude": -69.064,
                "depth_km": 85.0,
                "magnitude": 2.8,
                "magnitude_type": "MLv",
                "analyst": "Jere",
            }
        ],
    )
    (datos / "atribucion_seiscomp.csv").write_text(
        "n_fila_eventquery,fecha_eventquery,lat_eventquery,"
        "lon_eventquery,prof_eventquery,mag_eventquery,"
        "tipo_mag_eventquery,fecha_local,lat_local,lon_local,"
        "prof_local,mag_local,tipo_mag_local,analista,dt_seg,"
        "dlat,dlon,dist_km,n_candidatos,fuente\n"
        "293,2026-12-09 00:27:48,-18.0,-69.06,85.0,2.8,MLv,"
        "2026-12-09 00:27:48,-17.996,-69.064,85.0,2.8,MLv,"
        "Jere,0.0,0.004,0.004,0.614,1,seiscomp\n",
        encoding="utf-8",
    )


def test_solicitudes_eventos_conserva_todas_y_propaga_equivalentes(app):
    job = _job()
    admin, otro = _usuarios()
    _preparar_atribucion(job)
    referencia = _solicitud(
        job,
        admin,
        otro,
        "eventquery:000293",
        "notificada",
        source_id="eventquery",
    )
    cerrada = _solicitud(
        job, admin, otro, "seiscomp:000001", "cerrada"
    )

    por_evento, _por_fila = review.solicitudes_eventos(
        job.id, ["seiscomp", "eventquery"]
    )

    assert por_evento[("eventquery", "eventquery:000293")] == [
        {
            "id": referencia.id,
            "estado": "notificada",
            "etiqueta": "Notificada",
            "job_id": job.id,
            "otro_trabajo": False,
        }
    ]
    assert {
        "id": referencia.id,
        "estado": "notificada",
        "etiqueta": "Notificada",
        "job_id": job.id,
        "otro_trabajo": False,
    } in por_evento[("seiscomp", "seiscomp:000718")]
    assert por_evento[("seiscomp", "seiscomp:000001")] == [
        {
            "id": cerrada.id,
            "estado": "cerrada",
            "etiqueta": "Cerrada",
            "job_id": job.id,
            "otro_trabajo": False,
        }
    ]

    solo_local, _ = review.solicitudes_eventos(job.id, ["seiscomp"])
    assert ("eventquery", "eventquery:000293") not in solo_local
    assert {
        "id": referencia.id,
        "estado": "notificada",
        "etiqueta": "Notificada",
        "job_id": job.id,
        "otro_trabajo": False,
    } in solo_local[("seiscomp", "seiscomp:000718")]


def test_contar_solicitudes_por_estado_deduplica_solicitudes():
    eventos = [
        {
            "revision_solicitudes": [
                {"id": 1, "estado": "notificada"},
                {"id": 2, "estado": "en_proceso"},
            ]
        },
        {
            "revision_solicitudes": [
                {"id": 1, "estado": "notificada"},
                {"id": 2, "estado": "en_proceso"},
            ]
        },
        {
            "revision_solicitudes": [
                {"id": 3, "estado": "cerrada"},
                {"id": None, "estado": "borrador"},
                {"id": 4, "estado": "desconocido"},
            ]
        },
    ]

    assert review.contar_solicitudes_por_estado(eventos) == {
        "borrador": 0,
        "notificada": 1,
        "en_proceso": 1,
        "cerrada": 1,
    }


def test_estados_eventos_combina_solicitudes_y_bandejas(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _solicitud(job, admin, otro, "seiscomp:000001", "notificada")
    _solicitud(job, admin, otro, "seiscomp:000002", "cerrada")
    _bandeja(monkeypatch, job, otro, "seiscomp:000003")

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    notificada = estados[("seiscomp", "seiscomp:000001")]
    assert notificada["estado"] == "notificada"
    assert notificada["etiqueta"] == "Notificada"
    assert notificada["creada_por"] == "tester"
    assert notificada["asignada"] == "otro"
    assert notificada["activa"] is True

    cerrada = estados[("seiscomp", "seiscomp:000002")]
    assert cerrada["estado"] == "cerrada"
    assert cerrada["activa"] is False

    bandeja = estados[("seiscomp", "seiscomp:000003")]
    assert bandeja["estado"] == "en_bandeja"
    assert bandeja["bandeja_usuario"] == "otro"
    assert bandeja["propia"] is False


def test_estado_prioriza_solicitud_activa_sobre_bandeja(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _solicitud(job, admin, otro, "seiscomp:000001", "en_proceso")
    _bandeja(monkeypatch, job, otro, "seiscomp:000001")

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    info = estados[("seiscomp", "seiscomp:000001")]
    assert info["origen"] == "solicitud"
    assert info["estado"] == "en_proceso"


def test_estado_bandeja_propia_y_conflictos(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _solicitud(job, admin, otro, "seiscomp:000001", "notificada")
    _solicitud(job, admin, otro, "seiscomp:000002", "cerrada")
    fake = _bandeja(monkeypatch, job, otro, "seiscomp:000003")
    _bandeja(monkeypatch, job, admin, "seiscomp:000004", fake=fake)

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)
    propia = estados[("seiscomp", "seiscomp:000004")]
    assert propia["propia"] is True
    assert propia["estado"] == "en_bandeja"

    conflictos = review.conflictos(
        job.id,
        "seiscomp",
        [
            "seiscomp:000001",
            "seiscomp:000002",
            "seiscomp:000003",
            "seiscomp:000004",
        ],
        incluir_bandeja=True,
        user_id=admin.id,
    )
    por_evento = {
        conflicto["evento"]: conflicto for conflicto in conflictos
    }
    assert set(por_evento) == {
        "seiscomp:000001",
        "seiscomp:000003",
        "seiscomp:000004",
    }
    assert por_evento["seiscomp:000003"]["origen"] == "bandeja"
    assert por_evento["seiscomp:000004"]["propia"] is True
    assert "bandeja de otro" in review.texto_conflicto(
        por_evento["seiscomp:000003"]
    )
    assert "tu bandeja" in review.texto_conflicto(
        por_evento["seiscomp:000004"]
    )

    sin_bandeja = review.conflictos(
        job.id, "seiscomp", ["seiscomp:000003"]
    )
    assert sin_bandeja == []


def test_estado_permite_excluir_la_bandeja_propia(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    _bandeja(monkeypatch, job, admin, "seiscomp:000001")

    estados = review.estados_eventos(
        job.id,
        ["seiscomp"],
        admin.id,
        excluir_bandeja_user_id=admin.id,
    )

    assert estados == {}
    assert review.texto_conflicto(
        {
            "origen": "solicitud",
            "solicitud_id": 7,
            "etiqueta": "Borrador",
        }
    ) == "El evento ya está en la solicitud #7 (Borrador)."


def test_estados_lee_bandejas_de_otros_usuarios(app, monkeypatch):
    job = _job()
    admin, otro = _usuarios()
    fake = _bandeja(monkeypatch, job, otro, "seiscomp:000001")
    fake.datos[review_drafts.clave(job.id, admin.id)] = json.dumps(
        [
            {
                "fila": {
                    "fuente": "seiscomp",
                    "evento": "seiscomp:000002",
                },
                "assigned_to_id": admin.id,
                "kind": "solucion",
            }
        ]
    )

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    assert estados[("seiscomp", "seiscomp:000001")]["bandeja_usuario"] == (
        "otro"
    )
    assert estados[("seiscomp", "seiscomp:000002")]["propia"] is True


def test_estado_bandeja_referencia_se_propaga_al_evento_local(
    app, monkeypatch
):
    job = _job()
    admin, _otro = _usuarios()
    _preparar_atribucion(job)
    _bandeja(
        monkeypatch,
        job,
        admin,
        "eventquery:000293",
        fuente="eventquery",
    )

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    local = estados[("seiscomp", "seiscomp:000718")]
    assert local["estado"] == "en_bandeja"
    assert local["propia"] is True
    assert local["equivalente"] is True
    assert local["fuente"] == "seiscomp"
    assert local["fuente_original"] == "eventquery"
    assert local["evento_original"] == "eventquery:000293"
    assert local["fila_catalogo"] == 718
    assert local["event_time"] == "2026-12-09 00:27:48"


def test_estado_bandeja_local_se_propaga_a_la_referencia(
    app, monkeypatch
):
    job = _job()
    admin, _otro = _usuarios()
    _preparar_atribucion(job)
    _bandeja(
        monkeypatch,
        job,
        admin,
        "seiscomp:000718",
        fuente="seiscomp",
    )

    estados = review.estados_eventos(job.id, ["eventquery"], admin.id)

    referencia = estados[("eventquery", "eventquery:000293")]
    assert referencia["estado"] == "en_bandeja"
    assert referencia["propia"] is True
    assert referencia["equivalente"] is True
    assert referencia["fuente"] == "eventquery"
    assert referencia["fuente_original"] == "seiscomp"
    assert referencia["evento_original"] == "seiscomp:000718"


def test_estado_solicitud_activa_se_propaga_entre_fuentes(app):
    job = _job()
    admin, otro = _usuarios()
    _preparar_atribucion(job)
    _solicitud(
        job,
        admin,
        otro,
        "eventquery:000293",
        "notificada",
        source_id="eventquery",
    )

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    local = estados[("seiscomp", "seiscomp:000718")]
    assert local["estado"] == "notificada"
    assert local["activa"] is True
    assert local["equivalente"] is True
    assert local["fuente_original"] == "eventquery"


def test_estado_solicitud_antigua_usa_fuente_del_snapshot(app):
    job = _job()
    admin, otro = _usuarios()
    _preparar_atribucion(job)
    _solicitud(
        job,
        admin,
        otro,
        "eventquery:000293",
        "en_proceso",
        source_id="seiscomp",
        fila={
            "fuente": "eventquery",
            "evento": "eventquery:000293",
        },
    )

    estados = review.estados_eventos(job.id, ["seiscomp"], admin.id)

    local = estados[("seiscomp", "seiscomp:000718")]
    assert local["estado"] == "en_proceso"
    assert local["etiqueta"] == "En proceso"
    assert local["activa"] is True
    assert local["equivalente"] is True


def test_crear_solicitud_guarda_fuente_por_evento(app):
    job = _job()
    admin, otro = _usuarios()
    solicitud = review.crear_solicitud(
        job_id=job.id,
        source_id="seiscomp",
        created_by_id=admin.id,
        assigned_to_id=otro.id,
        note="",
        notified_at=utcnow(),
        eventos=[
            {
                "evento": "seiscomp:000718",
                "fila": {
                    "fuente": "seiscomp",
                    "evento": "seiscomp:000718",
                },
            },
            {
                "evento": "eventquery:000293",
                "fila": {
                    "fuente": "eventquery",
                    "evento": "eventquery:000293",
                },
            },
        ],
        report_path="revisiones/prueba.pdf",
        report_name="prueba.pdf",
        report_format="pdf",
    )
    db.session.commit()

    fuentes = {
        evento.event_id: evento.source_id for evento in solicitud.events
    }
    assert fuentes == {
        "seiscomp:000718": "seiscomp",
        "eventquery:000293": "eventquery",
    }


def test_conflictos_detecta_contraparte_referencia_en_bandeja(
    app, monkeypatch
):
    job = _job()
    admin, _otro = _usuarios()
    _preparar_atribucion(job)
    _bandeja(
        monkeypatch,
        job,
        admin,
        "eventquery:000293",
        fuente="eventquery",
    )

    conflictos = review.conflictos(
        job.id,
        "seiscomp",
        ["seiscomp:000718"],
        incluir_bandeja=True,
        user_id=admin.id,
    )

    assert len(conflictos) == 1
    assert conflictos[0]["evento"] == "seiscomp:000718"
    assert conflictos[0]["origen"] == "bandeja"
    assert conflictos[0]["equivalente"] is True
    assert conflictos[0]["propia"] is True
    assert conflictos[0]["evento_revision"] == "eventquery:000293"


def test_conflictos_detecta_contraparte_local_en_bandeja(
    app, monkeypatch
):
    job = _job()
    admin, _otro = _usuarios()
    _preparar_atribucion(job)
    _bandeja(
        monkeypatch,
        job,
        admin,
        "seiscomp:000718",
        fuente="seiscomp",
    )

    conflictos = review.conflictos(
        job.id,
        "eventquery",
        ["eventquery:000293"],
        incluir_bandeja=True,
        user_id=admin.id,
    )

    assert len(conflictos) == 1
    assert conflictos[0]["evento"] == "eventquery:000293"
    assert conflictos[0]["origen"] == "bandeja"
    assert conflictos[0]["equivalente"] is True
    assert conflictos[0]["evento_revision"] == "seiscomp:000718"


def test_conflictos_detecta_solicitud_activa_de_contraparte(app):
    job = _job()
    admin, otro = _usuarios()
    _preparar_atribucion(job)
    _solicitud(
        job,
        admin,
        otro,
        "eventquery:000293",
        "notificada",
        source_id="eventquery",
    )

    conflictos = review.conflictos(
        job.id, "seiscomp", ["seiscomp:000718"]
    )

    assert len(conflictos) == 1
    assert conflictos[0]["evento"] == "seiscomp:000718"
    assert conflictos[0]["origen"] == "solicitud"
    assert conflictos[0]["evento_revision"] == "eventquery:000293"
    assert conflictos[0]["equivalente"] is True


def test_conflictos_usa_candidato_guardado_sin_atribucion(
    app, monkeypatch
):
    job = _job()
    admin, _otro = _usuarios()
    _bandeja(
        monkeypatch,
        job,
        admin,
        "eventquery:000293",
        fuente="eventquery",
        fila_extra={
            "cruce": {
                "candidato": {
                    "fuente": "seiscomp",
                    "evento_local": "seiscomp:000718",
                }
            }
        },
    )

    conflictos = review.conflictos(
        job.id,
        "seiscomp",
        ["seiscomp:000718"],
        incluir_bandeja=True,
        user_id=admin.id,
    )

    assert len(conflictos) == 1
    assert conflictos[0]["origen"] == "bandeja"
    assert conflictos[0]["equivalente"] is True


def _preparar_canonico(job, source_id, eventos):
    workspace = crear_workspace(job.id)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, source_id),
        eventos,
    )


def test_estados_eventos_incluye_solicitudes_de_otros_trabajos(app):
    job_viejo = _job()
    job_nuevo = _job()
    admin, otro = _usuarios()
    _preparar_canonico(
        job_nuevo,
        "eventquery",
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000295",
                "source_event_id": "",
                "raw_index": 295,
                "event_time": "2026-12-09 02:55:19",
                "latitude": -21.68,
                "longitude": -68.80,
                "depth_km": 73.9,
                "magnitude": 2.2,
                "magnitude_type": "MLv",
            },
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000085",
                "source_event_id": "",
                "raw_index": 85,
                "event_time": "2026-12-03 15:53:29",
                "latitude": -34.05,
                "longitude": -70.13,
                "depth_km": 48.7,
                "magnitude": 2.8,
                "magnitude_type": "MLv",
            },
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000100",
                "source_event_id": "",
                "raw_index": 100,
                "event_time": "2026-12-15 10:00:00",
                "latitude": -30.0,
                "longitude": -71.0,
                "depth_km": 10.0,
                "magnitude": 2.0,
                "magnitude_type": "MLv",
            },
        ],
    )
    notificada = _solicitud(
        job_viejo,
        admin,
        otro,
        "eventquery:000101",
        "notificada",
        source_id="eventquery",
        event_time="2026-12-09 02:55:18",
        latitude=-21.67,
        longitude=-68.83,
        depth_km=69.9,
        magnitude=2.6,
    )
    cerrada = _solicitud(
        job_viejo,
        admin,
        otro,
        "eventquery:000100",
        "cerrada",
        source_id="eventquery",
        event_time="2026-12-03 15:53:29",
        latitude=-34.05,
        longitude=-70.13,
    )

    sin_otros = review.estados_eventos(
        job_nuevo.id, ["eventquery"], admin.id
    )
    assert sin_otros == {}

    estados = review.estados_eventos(
        job_nuevo.id,
        ["eventquery"],
        admin.id,
        incluir_otros_trabajos=True,
    )
    info = estados[("eventquery", "eventquery:000295")]
    assert info["estado"] == "notificada"
    assert info["otro_trabajo"] is True
    assert info["solicitud_job_id"] == job_viejo.id
    assert info["datos_cambiados"] is True
    campos = {cambio["campo"] for cambio in info["cambios"]}
    assert {"Hora", "Ubicación", "Profundidad", "Magnitud"} <= campos

    info_cerrada = estados[("eventquery", "eventquery:000085")]
    assert info_cerrada["estado"] == "cerrada"
    assert info_cerrada["otro_trabajo"] is True
    assert info_cerrada["datos_cambiados"] is False
    assert info_cerrada["cambios"] == []

    # El ID secuencial 000100 del trabajo viejo corresponde a otro evento
    # en el trabajo nuevo; no debe asociarse.
    assert ("eventquery", "eventquery:000100") not in estados

    por_evento, _ = review.solicitudes_eventos(
        job_nuevo.id, ["eventquery"], incluir_otros_trabajos=True
    )
    assert por_evento[("eventquery", "eventquery:000295")] == [
        {
            "id": notificada.id,
            "estado": "notificada",
            "etiqueta": "Notificada",
            "job_id": job_viejo.id,
            "otro_trabajo": True,
        }
    ]
    assert por_evento[("eventquery", "eventquery:000085")] == [
        {
            "id": cerrada.id,
            "estado": "cerrada",
            "etiqueta": "Cerrada",
            "job_id": job_viejo.id,
            "otro_trabajo": True,
        }
    ]


def test_conflictos_cross_job_bloquea_solo_si_no_cambiaron_los_datos(app):
    job_viejo = _job()
    job_nuevo = _job()
    admin, otro = _usuarios()
    _preparar_canonico(
        job_nuevo,
        "eventquery",
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000050",
                "source_event_id": "",
                "raw_index": 50,
                "event_time": "2026-12-05 10:00:00",
                "latitude": -33.0,
                "longitude": -71.0,
                "depth_km": 30.0,
                "magnitude": 3.0,
                "magnitude_type": "MLv",
            },
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000051",
                "source_event_id": "",
                "raw_index": 51,
                "event_time": "2026-12-05 11:00:00",
                "latitude": -34.0,
                "longitude": -72.0,
                "depth_km": 40.0,
                "magnitude": 3.2,
                "magnitude_type": "MLv",
            },
        ],
    )
    _solicitud(
        job_viejo,
        admin,
        otro,
        "eventquery:000050",
        "notificada",
        source_id="eventquery",
        event_time="2026-12-05 10:00:00",
        latitude=-33.0,
        longitude=-71.0,
        depth_km=30.0,
        magnitude=3.0,
    )
    _solicitud(
        job_viejo,
        admin,
        otro,
        "eventquery:000051",
        "notificada",
        source_id="eventquery",
        event_time="2026-12-05 11:00:00",
        latitude=-34.0,
        longitude=-72.0,
        depth_km=35.0,
        magnitude=3.2,
    )

    sin_cambios = review.conflictos(
        job_nuevo.id, "eventquery", ["eventquery:000050"]
    )
    assert len(sin_cambios) == 1
    assert sin_cambios[0]["otro_trabajo"] is True
    assert sin_cambios[0]["solicitud_job_id"] == job_viejo.id
    assert "del trabajo" in review.texto_conflicto(sin_cambios[0])

    cambiado = review.conflictos(
        job_nuevo.id, "eventquery", ["eventquery:000051"]
    )
    assert cambiado == []
