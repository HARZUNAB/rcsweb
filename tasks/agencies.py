"""Tarea de comparación con agencias externas."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from .celery_app import celery

log = logging.getLogger(__name__)


def _instante(texto: str) -> datetime:
    valor = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=UTC)
    return valor.astimezone(UTC)


@celery.task(name="tasks.comparar_agencias", bind=True)
def comparar_agencias(
    self,
    job_id: str,
    referencia: str,
    agencias: list[str],
    inicio: str,
    fin: str,
    minmag: float,
    referencia_etiqueta: str = "",
) -> dict:
    """Descarga y compara las agencias en segundo plano."""
    from app import create_app
    from app.services import agencies
    from app.services.workspace import ruta_workspace

    aplicacion = create_app()
    with aplicacion.app_context():
        log.info(
            "comparar_agencias job=%s referencia=%s agencias=%s",
            job_id,
            referencia,
            agencias,
        )
        self.update_state(
            state="PROGRESS",
            meta={"fase": "Preparando la comparación…", "fraccion": 0.0},
        )

        def progreso(fraccion: float, detalle: str) -> None:
            self.update_state(
                state="PROGRESS",
                meta={
                    "fase": detalle,
                    "fraccion": round(max(0.0, min(1.0, fraccion)), 3),
                },
            )

        try:
            resultado = agencies.generar(
                ruta_workspace(job_id),
                referencia,
                agencias,
                _instante(inicio),
                _instante(fin),
                float(minmag),
                referencia_etiqueta=referencia_etiqueta,
                progreso=progreso,
                task_id=self.request.id or "",
            )
        except Exception as exc:  # noqa: BLE001 - el estado queda en el workspace
            log.exception("Error al comparar con agencias")
            return {"estado": "error", "mensaje": str(exc)}

        return {
            "estado": "ok",
            "resumen": resultado["resumen"],
            "cobertura": resultado["cobertura"],
        }
