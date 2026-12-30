"""Pruebas de atribución con fases y avisos de cambio entre trabajos."""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime

from app.domain.catalogs import canonical
from app.extensions import db
from app.models import Job, User, nuevo_uuid
from app.services import indicios, preference_changes
from app.services.workspace import crear_workspace

CABECERA_ATRIBUCION = [
    "n_fila_eventquery",
    "fecha_eventquery",
    "lat_eventquery",
    "lon_eventquery",
    "prof_eventquery",
    "mag_eventquery",
    "tipo_mag_eventquery",
    "percibido",
    "fecha_local",
    "lat_local",
    "lon_local",
    "prof_local",
    "mag_local",
    "tipo_mag_local",
    "analista",
    "dt_seg",
    "dlat",
    "dlon",
    "dist_km",
    "n_candidatos",
    "fuente",
]

REFERENCIA = "2026-12-01 04:31:19"


def _evento(
    *,
    event_id: str,
    source_event_id: str,
    analyst: str,
    origin_id: str,
    event_time: str = REFERENCIA,
    latitude: float = -30.467,
    longitude: float = -69.316,
    fases: int = 0,
    estaciones: int = 0,
) -> dict:
    return {
        "source_id": "seiscomp",
        "event_id": event_id,
        "source_event_id": source_event_id,
        "event_time": event_time,
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": 6.1,
        "magnitude": 3.6,
        "magnitude_type": "MLv",
        "analyst": analyst,
        "origin_id": origin_id,
        "raw_index": 0,
        "raw": {},
        "origin_quality": {
            "used_phase_count": fases,
            "used_station_count": estaciones,
        },
    }


def _arribos(
    event_id: str,
    origin_id: str,
    *,
    manuales: int = 0,
    automaticas: int = 0,
    fase: str = "P",
) -> list[dict]:
    filas = []
    for indice in range(manuales):
        filas.append(
            {
                "source_id": "seiscomp",
                "event_id": event_id,
                "origin_id": origin_id,
                "phase": fase,
                "pick_status": "manual",
                "is_used_in_solution": True,
            }
        )
    for indice in range(automaticas):
        filas.append(
            {
                "source_id": "seiscomp",
                "event_id": event_id,
                "origin_id": origin_id,
                "phase": "P",
                "pick_status": "automatic",
                "is_used_in_solution": True,
            }
        )
    return filas


def _fila_atribucion(
    *,
    referencia: str,
    fecha_local: str,
    lat_local: float,
    lon_local: float,
    analista: str,
    dist_km: float,
    dt_seg: float = 0.0,
) -> dict:
    return {
        "n_fila_eventquery": referencia,
        "fecha_eventquery": REFERENCIA,
        "lat_eventquery": "-30.470",
        "lon_eventquery": "-69.320",
        "prof_eventquery": "6.1",
        "mag_eventquery": "3.6",
        "tipo_mag_eventquery": "MLv",
        "percibido": "N",
        "fecha_local": fecha_local,
        "lat_local": str(lat_local),
        "lon_local": str(lon_local),
        "prof_local": "6.1",
        "mag_local": "3.6",
        "tipo_mag_local": "MLv",
        "analista": analista,
        "dt_seg": str(dt_seg),
        "dlat": "0.003",
        "dlon": "0.004",
        "dist_km": str(dist_km),
        "n_candidatos": "1",
        "fuente": "seiscomp",
    }


def _escribir_workspace(
    workspace,
    *,
    eventos: list[dict],
    arribos: list[dict],
    atribuciones: list[dict],
) -> None:
    datos = workspace / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    canonical.escribir_registros(
        canonical.ruta_canonica(workspace, "seiscomp"), eventos
    )
    canonical.escribir_registros(
        canonical.ruta_arribos(workspace, "seiscomp"), arribos
    )
    with (datos / "atribucion_seiscomp.csv").open(
        "w", encoding="utf-8", newline=""
    ) as archivo:
        escritor = csv.DictWriter(
            archivo, fieldnames=CABECERA_ATRIBUCION
        )
        escritor.writeheader()
        escritor.writerows(atribuciones)


def test_atribucion_expone_fases_manuales_y_automaticas(tmp_path):
    workspace = tmp_path / "job"
    eatl = _evento(
        event_id="seiscomp:000022",
        source_event_id="csn_sc62026xmsjy",
        analyst="eatl",
        origin_id="orig-eatl",
        fases=5,
        estaciones=4,
    )
    harz = _evento(
        event_id="seiscomp:000023",
        source_event_id="csn_sc62026xmskm",
        analyst="harz",
        origin_id="orig-harz",
        latitude=-30.478,
        longitude=-69.347,
        fases=9,
        estaciones=5,
    )
    _escribir_workspace(
        workspace,
        eventos=[eatl, harz],
        arribos=(
            _arribos("seiscomp:000022", "orig-eatl", manuales=3, automaticas=2)
            + _arribos("seiscomp:000023", "orig-harz", manuales=8, automaticas=1)
        ),
        atribuciones=[
            _fila_atribucion(
                referencia="7",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="eatl",
                dist_km=0.5,
            ),
            _fila_atribucion(
                referencia="7",
                fecha_local=REFERENCIA,
                lat_local=-30.478,
                lon_local=-69.347,
                analista="harz",
                dist_km=2.7,
            ),
        ],
    )

    atribucion = indicios.atribucion_referencia(workspace, "7")
    preferente = atribucion["preferente"]
    assert preferente["analista"] == "eatl"
    assert preferente["fases_usadas"] == 5
    assert preferente["fases_manuales"] == 3
    assert preferente["fases_automaticas"] == 2
    assert preferente["estaciones_usadas"] == 4
    assert preferente["fases_por_tipo"]["P"] == {
        "manual": 3,
        "automatic": 2,
        "sin_dato": 0,
    }
    # La regla de atribución sigue siendo distancia/Δt; las fases son contexto.
    assert atribucion["otros"][0]["fases_usadas"] == 9
    assert preferente["fuente"] == "seiscomp"
    assert preferente["source_event_id"] == "csn_sc62026xmsjy"


def test_cambio_preferente_destaca_fases_manuales(tmp_path):
    anterior = tmp_path / "anterior"
    actual = tmp_path / "actual"
    jere = _evento(
        event_id="seiscomp:000023",
        source_event_id="csn_sc62026xmskm",
        analyst="Jere",
        origin_id="orig-jere",
        event_time="2026-12-01 04:31:21",
        fases=6,
        estaciones=4,
    )
    _escribir_workspace(
        anterior,
        eventos=[jere],
        arribos=_arribos(
            "seiscomp:000023", "orig-jere", manuales=4, automaticas=2
        ),
        atribuciones=[
            _fila_atribucion(
                referencia="7",
                fecha_local="2026-12-01 04:31:21",
                lat_local=-30.344,
                lon_local=-69.396,
                analista="Jere",
                dist_km=5.0,
                dt_seg=2.0,
            )
        ],
    )
    eatl = _evento(
        event_id="seiscomp:000022",
        source_event_id="csn_sc62026xmsjy",
        analyst="eatl",
        origin_id="orig-eatl",
        fases=9,
        estaciones=6,
    )
    _escribir_workspace(
        actual,
        eventos=[eatl],
        arribos=_arribos(
            "seiscomp:000022", "orig-eatl", manuales=8, automaticas=1
        ),
        atribuciones=[
            _fila_atribucion(
                referencia="19",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="eatl",
                dist_km=0.5,
            )
        ],
    )

    comparacion = preference_changes.comparar_workspaces(actual, anterior)

    assert comparacion["coincidencias"] == 1
    cambio = comparacion["cambios"][0]
    assert cambio["referencia"] == "19"
    assert cambio["anterior"]["analista"] == "Jere"
    assert cambio["actual"]["analista"] == "eatl"
    assert cambio["delta_fases"] == 3
    assert cambio["delta_manuales"] == 4
    assert cambio["delta_automaticas"] == -1
    assert cambio["clasificacion_fases"] == "manual"
    assert cambio["hay_mas_fases"] is True
    assert cambio["mas_fases_manuales"] is True
    assert "9 fases usadas (8 manuales, 1 automáticas)" in cambio[
        "resumen_actual"
    ]
    assert "6 fases usadas (4 manuales, 2 automáticas)" in cambio[
        "resumen_anterior"
    ]


def test_cambio_preferente_clasifica_fases_automaticas(tmp_path):
    anterior = tmp_path / "anterior"
    actual = tmp_path / "actual"
    primero = _evento(
        event_id="seiscomp:000022",
        source_event_id="uno",
        analyst="uno",
        origin_id="orig-uno",
        fases=4,
        estaciones=3,
    )
    segundo = _evento(
        event_id="seiscomp:000023",
        source_event_id="dos",
        analyst="dos",
        origin_id="orig-dos",
        fases=6,
        estaciones=4,
    )
    _escribir_workspace(
        anterior,
        eventos=[primero],
        arribos=_arribos("seiscomp:000022", "orig-uno", manuales=4),
        atribuciones=[
            _fila_atribucion(
                referencia="1",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="uno",
                dist_km=2.0,
            )
        ],
    )
    _escribir_workspace(
        actual,
        eventos=[segundo],
        arribos=_arribos(
            "seiscomp:000023", "orig-dos", manuales=4, automaticas=2
        ),
        atribuciones=[
            _fila_atribucion(
                referencia="2",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="dos",
                dist_km=0.2,
            )
        ],
    )

    cambio = preference_changes.comparar_workspaces(actual, anterior)[
        "cambios"
    ][0]

    assert cambio["delta_fases"] == 2
    assert cambio["clasificacion_fases"] == "automatica"
    assert cambio["hay_mas_fases"] is True
    assert cambio["mas_fases_automaticas"] is True
    assert cambio["mas_fases_manuales"] is False


def test_cambio_preferente_sin_detalle_de_fases(tmp_path):
    anterior = tmp_path / "anterior"
    actual = tmp_path / "actual"
    primero = _evento(
        event_id="seiscomp:000022",
        source_event_id="uno",
        analyst="uno",
        origin_id="orig-uno",
        fases=4,
        estaciones=3,
    )
    segundo = _evento(
        event_id="seiscomp:000023",
        source_event_id="dos",
        analyst="dos",
        origin_id="orig-dos",
        fases=6,
        estaciones=4,
    )
    _escribir_workspace(
        anterior,
        eventos=[primero],
        arribos=[],
        atribuciones=[
            _fila_atribucion(
                referencia="1",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="uno",
                dist_km=2.0,
            )
        ],
    )
    _escribir_workspace(
        actual,
        eventos=[segundo],
        arribos=[],
        atribuciones=[
            _fila_atribucion(
                referencia="2",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="dos",
                dist_km=0.2,
            )
        ],
    )

    cambio = preference_changes.comparar_workspaces(actual, anterior)[
        "cambios"
    ][0]

    assert cambio["anterior"]["fases_usadas"] == 4
    assert cambio["anterior"]["fases_manuales"] is None
    assert cambio["actual"]["fases_usadas"] == 6
    assert cambio["clasificacion_fases"] == "sin_dato"


def test_misma_solucion_preferente_no_genera_cambio(tmp_path):
    anterior = tmp_path / "anterior"
    actual = tmp_path / "actual"
    for workspace, fases in ((anterior, 3), (actual, 5)):
        evento = _evento(
            event_id="seiscomp:000022",
            source_event_id="csn_sc62026xmsjy",
            analyst="eatl",
            origin_id="orig-eatl",
            fases=fases,
            estaciones=3,
        )
        _escribir_workspace(
            workspace,
            eventos=[evento],
            arribos=_arribos(
                "seiscomp:000022", "orig-eatl", manuales=fases
            ),
            atribuciones=[
                _fila_atribucion(
                    referencia="7",
                    fecha_local=REFERENCIA,
                    lat_local=-30.467,
                    lon_local=-69.316,
                    analista="eatl",
                    dist_km=0.5,
                )
            ],
        )

    comparacion = preference_changes.comparar_workspaces(actual, anterior)

    assert comparacion["coincidencias"] == 1
    assert comparacion["cambios"] == []


def test_misma_solucion_reprocesada_genera_aviso_de_nueva_version(tmp_path):
    anterior = tmp_path / "anterior"
    actual = tmp_path / "actual"
    for workspace, origen, fases in (
        (anterior, "orig-viejo", 6),
        (actual, "orig-nuevo", 9),
    ):
        evento = _evento(
            event_id="seiscomp:000022",
            source_event_id="csn_sc62026xmsjy",
            analyst="eatl",
            origin_id=origen,
            fases=fases,
            estaciones=3,
        )
        _escribir_workspace(
            workspace,
            eventos=[evento],
            arribos=_arribos(
                "seiscomp:000022", origen, manuales=fases
            ),
            atribuciones=[
                _fila_atribucion(
                    referencia="7",
                    fecha_local=REFERENCIA,
                    lat_local=-30.467,
                    lon_local=-69.316,
                    analista="eatl",
                    dist_km=0.5,
                )
            ],
        )

    cambio = preference_changes.comparar_workspaces(actual, anterior)[
        "cambios"
    ][0]

    assert cambio["anterior"]["analista"] == "eatl"
    assert cambio["actual"]["analista"] == "eatl"
    assert cambio["nueva_version"] is True
    assert cambio["hay_mas_fases"] is True
    assert cambio["delta_fases"] == 3


def test_aviso_cambio_preferente_en_trabajo_evaluacion_y_publicacion(
    app, client, login, tmp_path
):
    admin = User.query.filter_by(username="tester").first()
    viejo = Job(
        id=nuevo_uuid(),
        status="done",
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 15, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
        created_by_id=admin.id,
    )
    nuevo = Job(
        id=nuevo_uuid(),
        status="done",
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 17, 23, 59, 59, tzinfo=UTC),
        created_at=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
        created_by_id=admin.id,
    )
    db.session.add_all([viejo, nuevo])
    db.session.commit()
    ws_viejo = crear_workspace(viejo.id)
    ws_nuevo = crear_workspace(nuevo.id)

    jere = _evento(
        event_id="seiscomp:000023",
        source_event_id="csn_sc62026xmskm",
        analyst="Jere",
        origin_id="orig-jere",
        event_time="2026-12-01 04:31:21",
        fases=6,
        estaciones=4,
    )
    _escribir_workspace(
        ws_viejo,
        eventos=[jere],
        arribos=_arribos(
            "seiscomp:000023", "orig-jere", manuales=4, automaticas=2
        ),
        atribuciones=[
            _fila_atribucion(
                referencia="7",
                fecha_local="2026-12-01 04:31:21",
                lat_local=-30.344,
                lon_local=-69.396,
                analista="Jere",
                dist_km=5.0,
                dt_seg=2.0,
            )
        ],
    )

    eatl = _evento(
        event_id="seiscomp:000022",
        source_event_id="csn_sc62026xmsjy",
        analyst="eatl",
        origin_id="orig-eatl",
        fases=9,
        estaciones=6,
    )
    _escribir_workspace(
        ws_nuevo,
        eventos=[eatl],
        arribos=_arribos(
            "seiscomp:000022", "orig-eatl", manuales=8, automaticas=1
        ),
        atribuciones=[
            _fila_atribucion(
                referencia="0",
                fecha_local=REFERENCIA,
                lat_local=-30.467,
                lon_local=-69.316,
                analista="eatl",
                dist_km=0.5,
            )
        ],
    )
    (ws_nuevo / "datos" / "eventquery.csv").write_text(
        ",Fecha_Hora,Latitud,Longitud,Prof.,Mag.,Tipo_mag.,Referencia\n"
        "0,2026-12-01 04:31:19,-30.470,-69.320,6.1,3.6,MLv,Prueba\n",
        encoding="utf-8",
    )
    (ws_nuevo / "resultados").mkdir(parents=True, exist_ok=True)
    (ws_nuevo / "resultados" / "indice.json").write_text(
        json.dumps(
            {
                "no_publicados": {},
                "no_actualizados": {},
                "repetidos": {},
                "catalogos": {
                    "eventquery": {
                        "archivo": "datos/eventquery.csv",
                        "filas": 1,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    canonical.escribir_registros(
        canonical.ruta_canonica(ws_nuevo, "eventquery"),
        [
            {
                "source_id": "eventquery",
                "event_id": "eventquery:000001",
                "source_event_id": "",
                "event_time": REFERENCIA,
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
    login()

    detalle_trabajo = client.get(f"/jobs/{nuevo.id}")
    assert detalle_trabajo.status_code == 200
    html_trabajo = detalle_trabajo.get_data(as_text=True)
    assert "Cambios respecto al trabajo anterior" in html_trabajo
    assert "Cambios de solución preferente" in html_trabajo
    assert "Trazabilidad entre trabajos" not in html_trabajo
    assert "Jere" in html_trabajo
    assert "eatl" in html_trabajo
    assert "+3 fases" in html_trabajo
    assert "Manuales" in html_trabajo
    assert "Evaluar revisión" in html_trabajo
    assert viejo.id[:8] in html_trabajo

    detalle_evento = client.get(
        f"/jobs/{nuevo.id}/resultados/catalogos/eventquery/0"
    )
    assert detalle_evento.status_code == 200
    html_evento = detalle_evento.get_data(as_text=True)
    assert "Cambió la solución preferente" in html_evento
    assert "Nueva solución con +3 fases" in html_evento
    assert "8 manuales" in html_evento
    assert "Evaluar revisión de publicación" in html_evento

    publicacion = client.get(
        f"/jobs/{nuevo.id}/paneles/publicacion/0"
    )
    assert publicacion.status_code == 200
    html_publicacion = publicacion.get_data(as_text=True)
    assert "Cambió la solución preferente" in html_publicacion
    assert "Se detectó un cambio de solución preferente" in html_publicacion
