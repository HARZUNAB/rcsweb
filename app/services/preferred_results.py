"""Filtra listados de resultados para considerar solo soluciones preferidas.

Los eventos repetidos, no actualizados y no publicados se analizan solo con la
solución preferida de cada evento local. Las soluciones no preferentes se
conservan en la atribución Eventquery y en los avisos de reemplazo, pero no
deben aparecer como eventos independientes en estos listados.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ..domain.catalogs import manifest as fuentes_manifest
from . import indicios

VERSION = 1


def _numero(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _clave_preferencia(
    fuente: str,
    fecha,
    lat,
    lon,
) -> tuple | None:
    lat_num = _numero(lat)
    lon_num = _numero(lon)
    tiempo = indicios._clave_tiempo(fecha)
    if not tiempo or lat_num is None or lon_num is None:
        return None
    return (
        str(fuente or ""),
        tiempo,
        round(lat_num, 3),
        round(lon_num, 3),
    )


def _estado_preferencia(
    indice: dict,
    fuente: str,
    fecha,
    lat,
    lon,
) -> bool | None:
    clave = _clave_preferencia(fuente, fecha, lat, lon)
    if clave is None:
        return None
    info = indice.get(clave)
    if not isinstance(info, dict):
        return None
    return bool(info.get("preferente"))


def _indice_preferencias(workspace: Path, indice=None) -> dict:
    if indice is not None:
        return indice
    return indicios.indice_preferencias_cruce(Path(workspace))


def filtrar_por_preferencia(
    workspace: Path,
    fuente: str,
    filas: list[dict],
    *,
    fecha_key: str,
    lat_key: str,
    lon_key: str,
    indice: dict | None = None,
) -> list[dict]:
    """Excluye filas cuya solución local sea no preferente en Eventquery.

    Si la fila no se puede asociar a una preferencia conocida (por ejemplo,
    eventos sin cruce o trabajos antiguos sin atribución), se conserva para no
    perder información.
    """
    if not filas:
        return []
    preferencias = _indice_preferencias(workspace, indice)
    if not preferencias:
        return list(filas)
    salida = []
    for fila in filas:
        estado = _estado_preferencia(
            preferencias,
            fuente,
            fila.get(fecha_key),
            fila.get(lat_key),
            fila.get(lon_key),
        )
        if estado is False:
            continue
        salida.append(fila)
    return salida


def filtrar_no_actualizados(
    workspace: Path,
    fuente: str,
    filas: list[dict],
    *,
    indice: dict | None = None,
) -> list[dict]:
    return filtrar_por_preferencia(
        workspace,
        fuente,
        filas,
        fecha_key="fecha_local",
        lat_key="lat_local",
        lon_key="lon_local",
        indice=indice,
    )


def filtrar_no_publicados(
    workspace: Path,
    fuente: str,
    filas: list[dict],
    *,
    indice: dict | None = None,
) -> list[dict]:
    return filtrar_por_preferencia(
        workspace,
        fuente,
        filas,
        fecha_key="Fecha_Hora",
        lat_key="Latitud",
        lon_key="Longitud",
        indice=indice,
    )


def _ventana_repetidos(sufijo: str | None) -> tuple[float, float] | None:
    if sufijo == "estricto":
        return 3.0, 1.0
    if sufijo == "amplio":
        return 6.0, 2.0
    return None


def _instante(valor) -> datetime | None:
    return indicios._instante(valor)


def _componentes_repetidos(
    filas: list[dict],
    max_seg: float,
    max_deg: float,
) -> list[list[int]] | None:
    datos = []
    for fila in filas:
        instante = _instante(fila.get("fecha_hora") or fila.get("Fecha_Hora"))
        lat = _numero(fila.get("latitud") or fila.get("Latitud"))
        lon = _numero(fila.get("longitud") or fila.get("Longitud"))
        if instante is None or lat is None or lon is None:
            return None
        datos.append((instante, lat, lon))
    vistos: set[int] = set()
    componentes: list[list[int]] = []
    for inicio in range(len(filas)):
        if inicio in vistos:
            continue
        pendientes = [inicio]
        vistos.add(inicio)
        componente: list[int] = []
        while pendientes:
            actual = pendientes.pop()
            componente.append(actual)
            t_actual, lat_actual, lon_actual = datos[actual]
            for otro in range(len(filas)):
                if otro in vistos:
                    continue
                t_otro, lat_otro, lon_otro = datos[otro]
                if (
                    abs((t_otro - t_actual).total_seconds()) <= max_seg
                    and abs(lat_otro - lat_actual) <= max_deg
                    and abs(lon_otro - lon_actual) <= max_deg
                ):
                    vistos.add(otro)
                    pendientes.append(otro)
        componentes.append(sorted(componente))
    return componentes


def filtrar_repetidos(
    workspace: Path,
    fuente: str,
    filas: list[dict],
    *,
    sufijo: str | None = None,
    indice: dict | None = None,
) -> list[dict]:
    """Conserva solo grupos repetidos formados por soluciones preferidas.

    Los informes de repetidos son archivos planos con una fila por solución
    duplicada. Se reconstruyen los grupos con la misma ventana temporal y
    espacial del detector; se descartan las filas no preferentes y un grupo
    que quede con menos de dos integrantes deja de ser un repetido.
    """
    if not filas or not fuente or not fuentes_manifest.es_local(fuente):
        return list(filas)
    ventana = _ventana_repetidos(sufijo)
    if ventana is None:
        return list(filas)
    preferencias = _indice_preferencias(workspace, indice)
    if not preferencias:
        return list(filas)
    componentes = _componentes_repetidos(filas, *ventana)
    if componentes is None:
        return list(filas)

    conservar: set[int] = set()
    for componente in componentes:
        estados = {
            indice_fila: _estado_preferencia(
                preferencias,
                fuente,
                filas[indice_fila].get("fecha_hora")
                or filas[indice_fila].get("Fecha_Hora"),
                filas[indice_fila].get("latitud")
                or filas[indice_fila].get("Latitud"),
                filas[indice_fila].get("longitud")
                or filas[indice_fila].get("Longitud"),
            )
            for indice_fila in componente
        }
        permitidos = [
            indice_fila
            for indice_fila in componente
            if estados[indice_fila] is not False
        ]
        if len(componente) == 1:
            if permitidos:
                conservar.update(permitidos)
        elif len(permitidos) >= 2:
            conservar.update(permitidos)
    return [
        fila for indice_fila, fila in enumerate(filas)
        if indice_fila in conservar
    ]


__all__ = [
    "VERSION",
    "filtrar_no_actualizados",
    "filtrar_no_publicados",
    "filtrar_por_preferencia",
    "filtrar_repetidos",
]
