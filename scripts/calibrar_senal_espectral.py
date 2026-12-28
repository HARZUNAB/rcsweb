"""Ejecuta la calibración visual de señal sobre el fixture de ejemplos.

Se ejecuta con el entorno de la app (por ejemplo dentro del contenedor ``web``
o con ``WORKSPACE_ROOT``/``DATABASE_URL``/``RCS_DISPONIBILIDAD_URL``
configurados). Solo analiza las estaciones etiquetadas de cada evento y no
guarda resultados en la base ni modifica el workspace.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from app import create_app
from app.domain.catalogs import canonical
from app.services import picks_coverage, picks_signal
from app.services.workspace import ruta_workspace

COLUMNAS_RESUMEN = [
    "fecha_hora",
    "job_id",
    "evento_id",
    "codigo",
    "etiqueta_visual",
    "encontrada",
    "estado",
    "p_snr_db",
    "s_snr_db",
    "p_entropia",
    "s_entropia",
    "p_planitud",
    "s_planitud",
    "p_kurtosis",
    "s_kurtosis",
    "p_crest_factor",
    "s_crest_factor",
    "p_pendiente_espectral",
    "s_pendiente_espectral",
    "coherencia_ref",
    "coherencia_multitaper_ref",
    "correlacion_envolvente_ref",
    "similitud_espectral_ref",
    "p_vertical_max",
    "p_vertical_median",
    "p_vertical_pos",
    "p_vertical_n",
    "p_horizontal_max",
    "p_horizontal_median",
    "p_horizontal_pos",
    "p_horizontal_n",
    "s_vertical_max",
    "s_vertical_median",
    "s_vertical_pos",
    "s_vertical_n",
    "s_horizontal_max",
    "s_horizontal_median",
    "s_horizontal_pos",
    "s_horizontal_n",
    "p_planitud_min",
    "p_planitud_median",
    "s_planitud_min",
    "s_planitud_median",
    "ruido_planitud_min",
    "ruido_planitud_median",
    "ruido_entropia_median",
    "ruido_concentracion_median",
    "ruido_pendiente_espectral_median",
    "ruido_potencia_max",
    "ruido_potencia_median",
    "componentes_p_pos",
    "componentes_s_pos",
    "bandas_p",
    "bandas_s",
]


def _cargar_fixture(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def _fila_resumen(estacion: dict) -> dict:
    return {clave: estacion.get(clave) for clave in COLUMNAS_RESUMEN}


def _evaluar_evento(app, evento_fixture: dict) -> dict:
    job_id = str(evento_fixture.get("job_id") or "").strip()
    if not job_id:
        return {
            "fecha_hora": evento_fixture["fecha_hora"],
            "omitido": "sin_job_id",
        }
    fuente = evento_fixture.get("fuente", "seiscomp")
    fecha_hora = evento_fixture["fecha_hora"]
    workspace = ruta_workspace(job_id)
    filas = picks_coverage.leer(workspace, fuente)
    fila = next(
        (
            item
            for item in filas
            if str(item.get("fecha_hora") or "").strip() == fecha_hora
        ),
        None,
    )
    if fila is None:
        return {
            "fecha_hora": fecha_hora,
            "job_id": job_id,
            "omitido": "evento_no_en_workspace",
        }
    evento_id = str(fila.get("evento"))
    eventos = {
        str(evento.get("event_id")): evento
        for evento in canonical.leer_canonico(workspace, fuente)
    }
    evento = eventos.get(evento_id)
    if evento is None:
        return {
            "fecha_hora": fecha_hora,
            "job_id": job_id,
            "evento_id": evento_id,
            "omitido": "sin_evento_canonico",
        }
    arribos = [
        arribo
        for arribo in canonical.leer_arribos(workspace, fuente)
        if str(arribo.get("event_id")) == evento_id
    ]
    sin_arribos = [
        estacion
        for estacion in canonical.leer_estaciones_sin_arribos(
            workspace, fuente
        )
        if str(estacion.get("event_id")) == evento_id
    ]
    detalle_completo = picks_signal.detalle_ampliado(
        evento,
        fila.get("detalle") or [],
        arribos,
        sin_arribos,
        400.0,
    )
    objetivos = [item["codigo"] for item in evento_fixture["estaciones"]]
    codigos = set(objetivos)
    presentes = {
        str(item.get("station") or "")
        for item in detalle_completo
    }
    detalle = [
        item
        for item in detalle_completo
        if str(item.get("station") or "") in codigos
    ]
    encontradas = sorted(presentes & codigos)
    resultado = picks_signal.analizar_evento(
        evento,
        detalle,
        arribos,
        max_candidatas=max(1, len(encontradas)),
    )
    detalle_resultado = resultado.get("detalle") or {}
    filas_senal = {
        fila_senal["etiqueta"].split(".")[-1]: fila_senal
        for fila_senal in picks_signal.filas_senal(detalle_resultado)
    }
    metricas = detalle_resultado.get("metricas") or {}
    estaciones = []
    for objetivo in evento_fixture["estaciones"]:
        codigo = objetivo["codigo"]
        fila_senal = filas_senal.get(codigo)
        por_banda = []
        for stream, bandas in metricas.items():
            if not isinstance(stream, str):
                continue
            partes = stream.split(".")
            if len(partes) < 2 or partes[1] != codigo:
                continue
            componente = (
                "vertical"
                if stream.split(".")[-1].endswith("Z")
                else "horizontal"
            )
            for banda, info in (bandas or {}).items():
                if not isinstance(info, dict):
                    continue
                por_banda.append(
                    {
                        "stream": stream,
                        "componente": componente,
                        "banda": banda,
                        "status": info.get("status"),
                        "clasificacion": info.get("clasificacion"),
                        "cc_max": info.get("cc_max"),
                        "sta_lta_max": info.get("sta_lta_max"),
                        "sta_lta_racha_s": info.get("sta_lta_racha_s"),
                        "s_sta_lta_max": info.get("s_sta_lta_max"),
                        "s_sta_lta_racha_s": info.get(
                            "s_sta_lta_racha_s"
                        ),
                        "s_p_observado_s": info.get("s_p_observado_s"),
                        "s_p_esperado_s": info.get("s_p_esperado_s"),
                        "espectral": info.get("espectral") or {},
                    }
                )
        if fila_senal is not None:
            estado = fila_senal["estado"]
            resumen = fila_senal
        elif codigo not in encontradas:
            estado = "fuera_de_candidatas"
            resumen = {}
        else:
            con_datos = any(
                item.get("status") == "CON_DATOS" for item in por_banda
            )
            estado = "sin_senal" if con_datos else "sin_datos"
            resumen = {}
        estaciones.append(
            {
                "codigo": codigo,
                "etiqueta_visual": objetivo["etiqueta"],
                "nota": objetivo.get("nota", ""),
                "encontrada": codigo in encontradas,
                "estado": estado,
                "p_snr_db": resumen.get("p_espectral_snr_db"),
                "s_snr_db": resumen.get("s_espectral_snr_db"),
                "p_entropia": resumen.get("p_espectral_entropia"),
                "s_entropia": resumen.get("s_espectral_entropia"),
                "p_planitud": resumen.get("p_espectral_planitud"),
                "s_planitud": resumen.get("s_espectral_planitud"),
                "p_kurtosis": resumen.get("p_espectral_kurtosis"),
                "s_kurtosis": resumen.get("s_espectral_kurtosis"),
                "p_crest_factor": resumen.get("p_espectral_crest_factor"),
                "s_crest_factor": resumen.get("s_espectral_crest_factor"),
                "p_pendiente_espectral": resumen.get(
                    "p_espectral_pendiente_espectral"
                ),
                "s_pendiente_espectral": resumen.get(
                    "s_espectral_pendiente_espectral"
                ),
                "coherencia_ref": resumen.get("coherencia_ref"),
                "coherencia_multitaper_ref": resumen.get(
                    "coherencia_multitaper_ref"
                ),
                "correlacion_envolvente_ref": resumen.get(
                    "correlacion_envolvente_ref"
                ),
                "similitud_espectral_ref": resumen.get(
                    "similitud_espectral_ref"
                ),
                "p_vertical_max": resumen.get("p_vertical_max"),
                "p_vertical_median": resumen.get("p_vertical_median"),
                "p_vertical_pos": resumen.get("p_vertical_pos", 0),
                "p_vertical_n": resumen.get("p_vertical_n", 0),
                "p_horizontal_max": resumen.get("p_horizontal_max"),
                "p_horizontal_median": resumen.get("p_horizontal_median"),
                "p_horizontal_pos": resumen.get("p_horizontal_pos", 0),
                "p_horizontal_n": resumen.get("p_horizontal_n", 0),
                "s_vertical_max": resumen.get("s_vertical_max"),
                "s_vertical_median": resumen.get("s_vertical_median"),
                "s_vertical_pos": resumen.get("s_vertical_pos", 0),
                "s_vertical_n": resumen.get("s_vertical_n", 0),
                "s_horizontal_max": resumen.get("s_horizontal_max"),
                "s_horizontal_median": resumen.get("s_horizontal_median"),
                "s_horizontal_pos": resumen.get("s_horizontal_pos", 0),
                "s_horizontal_n": resumen.get("s_horizontal_n", 0),
                "p_planitud_min": resumen.get("p_planitud_min"),
                "p_planitud_median": resumen.get("p_planitud_median"),
                "s_planitud_min": resumen.get("s_planitud_min"),
                "s_planitud_median": resumen.get("s_planitud_median"),
                "ruido_planitud_min": resumen.get("ruido_planitud_min"),
                "ruido_planitud_median": resumen.get(
                    "ruido_planitud_median"
                ),
                "ruido_entropia_median": resumen.get(
                    "ruido_entropia_median"
                ),
                "ruido_concentracion_median": resumen.get(
                    "ruido_concentracion_median"
                ),
                "ruido_pendiente_espectral_median": resumen.get(
                    "ruido_pendiente_espectral_median"
                ),
                "ruido_potencia_max": resumen.get("ruido_potencia_max"),
                "ruido_potencia_median": resumen.get(
                    "ruido_potencia_median"
                ),
                "componentes_p_pos": resumen.get("componentes_p_pos", 0),
                "componentes_s_pos": resumen.get("componentes_s_pos", 0),
                "bandas_p": resumen.get("p_espectral_banda") or "",
                "bandas_s": resumen.get("s_espectral_banda") or "",
                "por_banda": por_banda,
            }
        )
    return {
        "fecha_hora": fecha_hora,
        "job_id": job_id,
        "evento_id": evento_id,
        "fuente": fuente,
        "estado_senal": resultado.get("senal_estado"),
        "senal_n": resultado.get("senal_n"),
        "encontradas": encontradas,
        "estaciones": estaciones,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixture",
        default="tests/fixtures/senal_calibracion.json",
        help="Ruta del fixture JSON con etiquetas visuales.",
    )
    parser.add_argument(
        "--salida",
        default="",
        help="Archivo de salida .json o .csv.",
    )
    parser.add_argument(
        "--fecha",
        default="",
        help="Filtra un único evento por fecha_hora exacta.",
    )
    args = parser.parse_args()
    fixture = _cargar_fixture(Path(args.fixture))
    app = create_app()
    eventos = []
    with app.app_context():
        for evento_fixture in fixture["eventos"]:
            if args.fecha and evento_fixture["fecha_hora"] != args.fecha:
                continue
            if not evento_fixture.get("job_id"):
                continue
            resultado = _evaluar_evento(app, evento_fixture)
            eventos.append(resultado)
            print(
                f"{resultado.get('fecha_hora')} "
                f"{resultado.get('evento_id', '')} "
                f"{resultado.get('omitido', 'ok')}"
            )
    datos = {
        "version": fixture.get("version", 1),
        "fixture": str(args.fixture),
        "eventos": eventos,
    }
    if args.salida:
        ruta = Path(args.salida)
        if ruta.suffix.lower() == ".csv":
            with ruta.open(
                "w", encoding="utf-8-sig", newline=""
            ) as archivo:
                escritor = csv.DictWriter(
                    archivo, fieldnames=COLUMNAS_RESUMEN
                )
                escritor.writeheader()
                for evento in eventos:
                    for estacion in evento.get("estaciones", []):
                        fila = {
                            clave: estacion.get(clave)
                            for clave in COLUMNAS_RESUMEN[3:]
                        }
                        fila.update(
                            {
                                "fecha_hora": evento["fecha_hora"],
                                "job_id": evento["job_id"],
                                "evento_id": evento["evento_id"],
                            }
                        )
                        escritor.writerow(fila)
        else:
            ruta.write_text(
                json.dumps(datos, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        print(f"Salida: {ruta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
