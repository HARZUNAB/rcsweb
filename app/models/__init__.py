"""Modelos de datos de rcsweb.

En la etapa 1 los resultados del pipeline siguen viviendo en CSV/JSON dentro de
``workspace/<job>``; estas tablas guardan estado, metadatos y auditoría.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from flask_login import UserMixin
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db, login_manager


def utcnow() -> datetime:
    return datetime.now(UTC)


def nuevo_uuid() -> str:
    return str(uuid.uuid4())


def _entero_ondas(valor) -> int:
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="analista")
    analyst_code: Mapped[str | None] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    roles = relationship(
        "UserRole",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="UserRole.role",
    )
    alias_rows = relationship(
        "UserAnalystAlias",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="UserAnalystAlias.orden",
    )

    @property
    def analyst_aliases(self) -> str | None:
        valores = [fila.alias for fila in self.alias_rows if fila.alias]
        return ", ".join(valores) if valores else None

    @analyst_aliases.setter
    def analyst_aliases(self, valor) -> None:
        if valor is None:
            self.alias_rows = []
            return
        if isinstance(valor, str):
            partes = re.split(r"[;,]", valor)
        else:
            partes = list(valor)
        vistos: set[str] = set()
        existentes = {
            fila.alias: fila for fila in list(self.alias_rows)
        }
        filas = []
        for parte in partes:
            limpio = str(parte or "").strip()
            if not limpio or limpio in vistos:
                continue
            vistos.add(limpio)
            fila = existentes.pop(limpio, None)
            if fila is None:
                fila = UserAnalystAlias(alias=limpio)
            fila.orden = len(filas)
            filas.append(fila)
        self.alias_rows[:] = filas

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:  # Flask-Login
        return self.active

    def __repr__(self) -> str:  # pragma: no cover - ayuda de depuración
        return f"<User {self.username}>"


class UserRole(db.Model):
    """Rol adicional de un usuario.

    ``users.role`` se conserva como rol principal/legado; la autorización usa
    la unión de esta tabla con ese valor.
    """

    __tablename__ = "user_roles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)

    user = relationship("User", back_populates="roles")


class UserAnalystAlias(db.Model):
    """Alias atómicos de analista asociados a un usuario."""

    __tablename__ = "user_analyst_aliases"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "alias",
            name="uq_user_analyst_aliases_user_alias",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    alias: Mapped[str] = mapped_column(String(255))
    orden: Mapped[int] = mapped_column(Integer, default=0)

    user = relationship("User", back_populates="alias_rows")


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    return db.session.get(User, int(user_id))


class CatalogRequest(db.Model):
    """Solicitud de adquisición de catálogos (subida o SSH)."""

    __tablename__ = "catalog_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuevo_uuid)
    mode: Mapped[str] = mapped_column(String(16), default="upload")
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    current_step: Mapped[str | None] = mapped_column(String(80))
    primary_source: Mapped[str | None] = mapped_column(String(32))
    station_radius_km: Mapped[int | None] = mapped_column(Integer)
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    server: Mapped[str | None] = mapped_column(String(255))
    remote_user: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    job_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)

    requested_by = relationship("User")
    files = relationship(
        "CatalogRequestFile",
        back_populates="request",
        cascade="all, delete-orphan",
    )
    source_rows = relationship(
        "CatalogRequestSource",
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="CatalogRequestSource.orden",
    )

    @property
    def direct_sources(self) -> list[dict] | None:
        filas = [
            {
                "id": fila.source_id,
                "alias": fila.alias,
                "format": fila.formato,
            }
            for fila in self.source_rows
            if fila.source_id
        ]
        return filas or None

    @direct_sources.setter
    def direct_sources(self, items) -> None:
        filas = []
        vistos: set[str] = set()
        existentes = {
            fila.source_id: fila for fila in list(self.source_rows)
        }
        for item in items or []:
            if isinstance(item, str):
                source_id = item.strip()
                alias = ""
                formato = ""
            elif isinstance(item, dict):
                source_id = str(
                    item.get("id") or item.get("source_id") or ""
                ).strip()
                alias = str(item.get("alias") or "").strip()
                formato = str(
                    item.get("format") or item.get("formato") or ""
                ).strip()
            else:
                continue
            if not source_id or source_id in vistos:
                continue
            vistos.add(source_id)
            fila = existentes.pop(source_id, None)
            if fila is None:
                fila = CatalogRequestSource(source_id=source_id)
            fila.alias = alias
            fila.formato = formato
            fila.orden = len(filas)
            filas.append(fila)
        self.source_rows[:] = filas

    @property
    def inicio14(self) -> str:
        return self.period_start.strftime("%Y%m%d%H%M%S") if self.period_start else ""

    @property
    def fin14(self) -> str:
        return self.period_end.strftime("%Y%m%d%H%M%S") if self.period_end else ""

    def __repr__(self) -> str:  # pragma: no cover
        return f"<CatalogRequest {self.id} {self.mode} {self.status}>"


class CatalogRequestFile(db.Model):
    __tablename__ = "catalog_request_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(
        ForeignKey("catalog_requests.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32))
    format: Mapped[str] = mapped_column(String(32), default="")
    display_name: Mapped[str | None] = mapped_column(String(80))
    progress: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    stored_path: Mapped[str | None] = mapped_column(String(255))
    original_name: Mapped[str | None] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    message: Mapped[str | None] = mapped_column(Text)

    request = relationship("CatalogRequest", back_populates="files")


class CatalogRequestSource(db.Model):
    """Fuente directa solicitada sin archivo (por ejemplo, base central)."""

    __tablename__ = "catalog_request_sources"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "source_id",
            name="uq_catalog_request_sources_request_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(
        ForeignKey("catalog_requests.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(String(64))
    alias: Mapped[str] = mapped_column(String(80), default="")
    formato: Mapped[str] = mapped_column(String(32), default="")
    orden: Mapped[int] = mapped_column(Integer, default=0)

    request = relationship("CatalogRequest", back_populates="source_rows")


class Job(db.Model):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuevo_uuid)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    current_step: Mapped[str | None] = mapped_column(String(80))
    station_radius_km: Mapped[int | None] = mapped_column(Integer)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(16), default="upload")
    catalog_request_id: Mapped[str | None] = mapped_column(
        ForeignKey("catalog_requests.id", ondelete="SET NULL")
    )

    created_by = relationship("User", foreign_keys=[created_by_id])
    catalog_request = relationship("CatalogRequest")
    files = relationship("JobFile", back_populates="job", cascade="all, delete-orphan")
    steps = relationship("JobStep", back_populates="job", cascade="all, delete-orphan")
    artifacts = relationship("JobArtifact", back_populates="job", cascade="all, delete-orphan")
    sources = relationship("JobSource", back_populates="job", cascade="all, delete-orphan")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Job {self.id} {self.status}>"

    @property
    def inicio14(self) -> str:
        return self.period_start.strftime("%Y%m%d%H%M%S") if self.period_start else ""

    @property
    def fin14(self) -> str:
        return self.period_end.strftime("%Y%m%d%H%M%S") if self.period_end else ""

    @property
    def activo(self) -> bool:
        return self.status in ("queued", "running", "cancelling")

    @property
    def duracion_seg(self) -> int | None:
        if not self.started_at:
            return None
        inicio = self.started_at
        fin = self.finished_at or utcnow()
        if inicio.tzinfo is None:
            inicio = inicio.replace(tzinfo=UTC)
        if fin.tzinfo is None:
            fin = fin.replace(tzinfo=UTC)
        return max(0, int((fin - inicio).total_seconds()))


class JobFile(db.Model):
    __tablename__ = "job_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # id de la fuente en el manifiesto
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job = relationship("Job", back_populates="files")


class JobSource(db.Model):
    """Fuente de catálogo seleccionada para un trabajo."""

    __tablename__ = "job_sources"
    __table_args__ = (UniqueConstraint("job_id", "kind", name="uq_job_sources_job_kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    alias: Mapped[str] = mapped_column(String(80), default="")
    format: Mapped[str] = mapped_column(String(32), default="")
    role: Mapped[str] = mapped_column(String(24), default="local_secundaria")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ok")
    message: Mapped[str | None] = mapped_column(Text)
    catalog_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_request_files.id", ondelete="SET NULL")
    )

    job = relationship("Job", back_populates="sources")
    catalog_file = relationship("CatalogRequestFile")
    capability_rows = relationship(
        "JobSourceCapability",
        back_populates="job_source",
        cascade="all, delete-orphan",
        order_by="JobSourceCapability.orden",
    )

    @property
    def capabilities(self) -> list[str] | None:
        valores = [
            fila.capability
            for fila in self.capability_rows
            if fila.capability
        ]
        return valores or None

    @capabilities.setter
    def capabilities(self, valor) -> None:
        if valor is None:
            self.capability_rows = []
            return
        if isinstance(valor, dict):
            partes = list(valor.keys())
        elif isinstance(valor, str):
            partes = [valor]
        else:
            partes = list(valor)
        vistos: set[str] = set()
        existentes = {
            fila.capability: fila
            for fila in list(self.capability_rows)
        }
        filas = []
        for parte in partes:
            limpio = str(parte or "").strip()
            if not limpio or limpio in vistos:
                continue
            vistos.add(limpio)
            fila = existentes.pop(limpio, None)
            if fila is None:
                fila = JobSourceCapability(capability=limpio)
            fila.orden = len(filas)
            filas.append(fila)
        self.capability_rows[:] = filas

    @property
    def format_efectivo(self) -> str:
        return self.format or self.kind

    @property
    def alias_mostrado(self) -> str:
        return self.alias or self.kind

    @property
    def capacidades(self) -> set[str]:
        return set(self.capabilities or ())


class JobSourceCapability(db.Model):
    """Capacidad atómica declarada para una fuente del trabajo."""

    __tablename__ = "job_source_capabilities"
    __table_args__ = (
        UniqueConstraint(
            "job_source_id",
            "capability",
            name="uq_job_source_capabilities_source_capability",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="CASCADE"), index=True
    )
    capability: Mapped[str] = mapped_column(String(64))
    orden: Mapped[int] = mapped_column(Integer, default=0)

    job_source = relationship("JobSource", back_populates="capability_rows")


class CatalogEvent(db.Model):
    """Evento del catálogo canónico de una fuente."""

    __tablename__ = "catalog_events"
    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_id", "event_id", name="uq_catalog_events_job_source_event"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(128), index=True)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    depth_km: Mapped[float | None] = mapped_column(Float)
    magnitude: Mapped[float | None] = mapped_column(Float)
    magnitude_type: Mapped[str] = mapped_column(String(16), default="")
    agency: Mapped[str] = mapped_column(String(80), default="")
    analyst: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(32), default="")
    is_preferred: Mapped[bool] = mapped_column(Boolean, default=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    raw: Mapped[dict | None] = mapped_column(JSON)


class Station(db.Model):
    """Inventario de estaciones/canales aportado por una fuente."""

    __tablename__ = "stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    network: Mapped[str] = mapped_column(String(16), default="")
    station: Mapped[str] = mapped_column(String(16), default="")
    location: Mapped[str] = mapped_column(String(16), default="")
    channel: Mapped[str] = mapped_column(String(16), default="")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    elevation_m: Mapped[float | None] = mapped_column(Float)
    depth_m: Mapped[float | None] = mapped_column(Float)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sample_rate: Mapped[float | None] = mapped_column(Float)
    response: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="")


class Arrival(db.Model):
    """Arribo/pick de un origen, con estado manual/automático."""

    __tablename__ = "arrivals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(128), index=True)
    origin_id: Mapped[str] = mapped_column(String(128), default="")
    network: Mapped[str] = mapped_column(String(16), default="")
    station: Mapped[str] = mapped_column(String(16), default="")
    location: Mapped[str] = mapped_column(String(16), default="")
    channel: Mapped[str] = mapped_column(String(16), default="")
    phase: Mapped[str] = mapped_column(String(16), default="")
    pick_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pick_status: Mapped[str] = mapped_column(String(16), default="")
    is_used_in_solution: Mapped[bool | None] = mapped_column(Boolean)
    weight: Mapped[float | None] = mapped_column(Float)
    polarity: Mapped[str] = mapped_column(String(16), default="")
    residual: Mapped[float | None] = mapped_column(Float)
    distance_km: Mapped[float | None] = mapped_column(Float)
    azimuth: Mapped[float | None] = mapped_column(Float)
    snr: Mapped[float | None] = mapped_column(Float)
    qc: Mapped[str] = mapped_column(String(32), default="")
    picker_probability: Mapped[float | None] = mapped_column(Float)


class WaveformAvailability(db.Model):
    """Resultado del chequeo de formas de onda por estación/evento."""

    __tablename__ = "waveform_availability"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(128), index=True)
    network: Mapped[str] = mapped_column(String(16), default="")
    station: Mapped[str] = mapped_column(String(16), default="")
    location: Mapped[str] = mapped_column(String(16), default="")
    channel: Mapped[str] = mapped_column(String(16), default="")
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="not_checked")
    source: Mapped[str] = mapped_column(String(32), default="")
    coverage_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    coverage_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class PicksSignalResult(db.Model):
    """Resultado persistente del análisis de señal de cobertura de picks.

    Se guarda por evento y huella de entrada. Si el evento, sus candidatas o la
    regla cambian, la huella cambia y el resultado anterior deja de aplicarse.
    """

    __tablename__ = "picks_signal_results"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "event_id",
            "fingerprint",
            "rule_version",
            name="uq_picks_signal_results_event_fingerprint_rule",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=nuevo_uuid
    )
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(160), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    rule_version: Mapped[str] = mapped_column(String(64), index=True)
    estado: Mapped[str] = mapped_column(
        String(24), default="pendiente", index=True
    )
    senal_n: Mapped[int] = mapped_column(Integer, default=0)
    senal_estaciones: Mapped[str] = mapped_column(Text, default="")
    detalle: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    analizado_en: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PicksSignalRun(db.Model):
    """Corrida persistente del análisis de señal."""

    __tablename__ = "picks_signal_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=nuevo_uuid
    )
    job_id: Mapped[str] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(
        String(24), default="queued", index=True
    )
    scope: Mapped[str] = mapped_column(String(24), default="todos")
    total: Mapped[int] = mapped_column(Integer, default=0)
    processed: Mapped[int] = mapped_column(Integer, default=0)
    con_senal: Mapped[int] = mapped_column(Integer, default=0)
    sin_senal: Mapped[int] = mapped_column(Integer, default=0)
    sin_datos: Mapped[int] = mapped_column(Integer, default=0)
    errores: Mapped[int] = mapped_column(Integer, default=0)
    batch_size: Mapped[int] = mapped_column(Integer, default=25)
    current_event: Mapped[str] = mapped_column(String(160), default="")
    message: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    items = relationship(
        "PicksSignalRunItem",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="PicksSignalRunItem.position",
    )


class PicksSignalRunItem(db.Model):
    """Evento incluido en una corrida de señal."""

    __tablename__ = "picks_signal_run_items"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "event_id",
            name="uq_picks_signal_run_items_run_event",
        ),
        Index(
            "ix_picks_signal_run_items_run_status_pos",
            "run_id",
            "status",
            "position",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("picks_signal_runs.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[str] = mapped_column(String(160), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(
        String(24), default="pending", index=True
    )
    error: Mapped[str | None] = mapped_column(Text)
    analyzed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    run = relationship("PicksSignalRun", back_populates="items")


class JobStep(db.Model):
    __tablename__ = "job_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    script: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    exit_code: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    log_path: Mapped[str | None] = mapped_column(String(255))

    job = relationship("Job", back_populates="steps")

    @property
    def duracion_seg(self) -> int | None:
        if not self.started_at:
            return None
        inicio = self.started_at
        fin = self.finished_at or utcnow()
        if inicio.tzinfo is None:
            inicio = inicio.replace(tzinfo=UTC)
        if fin.tzinfo is None:
            fin = fin.replace(tzinfo=UTC)
        return max(0, int((fin - inicio).total_seconds()))

    @property
    def motivo_omitido(self) -> str:
        if self.status != "skipped":
            return ""
        if self.script in ("revisar_excluidos", "repetidos_excluidos"):
            return "sin excluidos"
        if self.script == "enriquecer_residuales":
            return "sin residuales"
        return "no aplica"


class JobArtifact(db.Model):
    __tablename__ = "job_artifacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(48))
    ruta: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str | None] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer, default=0)

    job = relationship("Job", back_populates="artifacts")


class EventReviewRequest(db.Model):
    """Solicitud de revisión posterior de un evento.

    Tabla histórica del flujo por evento. El flujo vigente usa
    :class:`ReviewRequest` con varios eventos y PDF adjunto.
    """

    __tablename__ = "event_review_requests"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_id",
            "event_id",
            name="uq_event_review_requests_job_source_event",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(128), index=True)
    source_event_id: Mapped[str] = mapped_column(String(128), default="")
    requested_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="solicitada")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    job = relationship("Job")
    requested_by = relationship("User")


ESTADOS_REVISION = ("borrador", "notificada", "en_proceso", "cerrada")


class ReviewRequest(db.Model):
    """Solicitud de revisión con uno o más eventos y PDF adjunto."""

    __tablename__ = "review_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    assigned_to_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="notificada", index=True
    )
    kind: Mapped[str] = mapped_column(
        String(20), default="solucion", index=True
    )
    note: Mapped[str | None] = mapped_column(Text)
    report_path: Mapped[str | None] = mapped_column(String(255))
    report_name: Mapped[str | None] = mapped_column(String(255))
    report_format: Mapped[str] = mapped_column(String(8), default="pdf")
    notified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closing_note: Mapped[str | None] = mapped_column(Text)
    email_to: Mapped[str | None] = mapped_column(String(255))
    email_attach_report: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_skipped: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    email_error: Mapped[str | None] = mapped_column(Text)
    evidence_path: Mapped[str | None] = mapped_column(String(255))
    evidence_name: Mapped[str | None] = mapped_column(String(255))
    evidence_size: Mapped[int | None] = mapped_column(Integer)
    evidence_sha256: Mapped[str | None] = mapped_column(String(64))
    evidence_uploaded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    job = relationship("Job")
    created_by = relationship("User", foreign_keys=[created_by_id])
    assigned_to = relationship("User", foreign_keys=[assigned_to_id])
    events = relationship(
        "ReviewRequestEvent",
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="ReviewRequestEvent.id",
    )
    cc_rows = relationship(
        "ReviewRequestCCRecipient",
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="ReviewRequestCCRecipient.orden",
    )
    notifications = relationship(
        "ReviewRequestNotification",
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="ReviewRequestNotification.id",
    )

    @property
    def email_cc(self) -> str | None:
        valores = [
            fila.email for fila in self.cc_rows if fila.email
        ]
        return ", ".join(valores) if valores else None

    @email_cc.setter
    def email_cc(self, valor) -> None:
        if isinstance(valor, str):
            partes = re.split(r"[;,]", valor)
        elif valor:
            partes = list(valor)
        else:
            partes = []
        vistos: set[str] = set()
        existentes = {
            fila.email.casefold(): fila for fila in list(self.cc_rows)
        }
        filas = []
        for parte in partes:
            limpio = str(parte or "").strip()
            clave = limpio.casefold()
            if not limpio or clave in vistos:
                continue
            vistos.add(clave)
            fila = existentes.pop(clave, None)
            if fila is None:
                fila = ReviewRequestCCRecipient(email=limpio)
            else:
                fila.email = limpio
            fila.orden = len(filas)
            filas.append(fila)
        self.cc_rows[:] = filas


class ReviewRequestCCRecipient(db.Model):
    """Destinatario individual en copia de una solicitud de revisión."""

    __tablename__ = "review_request_cc_recipients"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "email",
            name="uq_review_request_cc_recipients_request_email",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("review_requests.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(255))
    orden: Mapped[int] = mapped_column(Integer, default=0)

    request = relationship(
        "ReviewRequest", back_populates="cc_rows"
    )


class ReviewRequestNotification(db.Model):
    """Intento de notificación de una solicitud de revisión."""

    __tablename__ = "review_request_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("review_requests.id", ondelete="CASCADE"), index=True
    )
    sender_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    channel: Mapped[str] = mapped_column(String(20), default="correo")
    status: Mapped[str] = mapped_column(
        String(20), default="error", index=True
    )
    attach_report: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    message_id: Mapped[str | None] = mapped_column(String(255))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    request = relationship("ReviewRequest", back_populates="notifications")
    sender = relationship("User", foreign_keys=[sender_id])
    recipients = relationship(
        "ReviewRequestNotificationRecipient",
        back_populates="notification",
        cascade="all, delete-orphan",
        order_by="ReviewRequestNotificationRecipient.id",
    )


class ReviewRequestNotificationRecipient(db.Model):
    """Destinatario individual de una notificación de revisión."""

    __tablename__ = "review_request_notification_recipients"
    __table_args__ = (
        UniqueConstraint(
            "notification_id",
            "kind",
            "email",
            name="uq_review_request_notification_recipients_kind_email",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notification_id: Mapped[int] = mapped_column(
        ForeignKey("review_request_notifications.id", ondelete="CASCADE"),
        index=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    email: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(8), default="to")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    notification = relationship(
        "ReviewRequestNotification", back_populates="recipients"
    )
    user = relationship("User", foreign_keys=[user_id])


class ReviewRequestEvent(db.Model):
    """Evento incluido en una solicitud de revisión."""

    __tablename__ = "review_request_events"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "source_id",
            "event_id",
            name="uq_review_request_events_request_source_event",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("review_requests.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(128), index=True)
    source_event_id: Mapped[str] = mapped_column(String(128), default="")
    fila_catalogo: Mapped[int | None] = mapped_column(Integer)
    event_time: Mapped[str] = mapped_column(String(32), default="")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    depth_km: Mapped[float | None] = mapped_column(Float)
    magnitude: Mapped[float | None] = mapped_column(Float)
    magnitude_type: Mapped[str] = mapped_column(String(16), default="")
    analyst: Mapped[str] = mapped_column(String(80), default="")
    priority: Mapped[str] = mapped_column(String(20), default="")
    motive: Mapped[str] = mapped_column(String(20), default="")
    parameters_changed: Mapped[bool] = mapped_column(Boolean, default=False)
    unpublished: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_url: Mapped[str | None] = mapped_column(String(1000))
    observation: Mapped[str | None] = mapped_column(Text)
    fila: Mapped[dict | None] = mapped_column(JSON)

    request = relationship("ReviewRequest", back_populates="events")
    waveform = relationship(
        "ReviewRequestEventWaveform",
        back_populates="event",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def ondas(self) -> dict | None:
        fila = self.waveform
        if fila is None:
            return None
        return {
            "consultadas": fila.consultadas,
            "disponibles": fila.disponibles,
            "sin_datos": fila.sin_datos,
            "consultado_en": fila.consultado_en or "",
        }

    @ondas.setter
    def ondas(self, valor) -> None:
        if not isinstance(valor, dict) or not valor:
            self.waveform = None
            return
        fila = self.waveform
        if fila is None:
            fila = ReviewRequestEventWaveform()
        fila.disponibles = _entero_ondas(valor.get("disponibles"))
        fila.consultadas = _entero_ondas(valor.get("consultadas"))
        fila.sin_datos = _entero_ondas(valor.get("sin_datos"))
        fila.consultado_en = str(valor.get("consultado_en") or "")
        self.waveform = fila


class ReviewRequestEventWaveform(db.Model):
    """Resumen atómico de disponibilidad de formas de onda del evento."""

    __tablename__ = "review_request_event_waveforms"

    event_id: Mapped[int] = mapped_column(
        ForeignKey("review_request_events.id", ondelete="CASCADE"),
        primary_key=True,
    )
    disponibles: Mapped[int] = mapped_column(Integer, default=0)
    consultadas: Mapped[int] = mapped_column(Integer, default=0)
    sin_datos: Mapped[int] = mapped_column(Integer, default=0)
    consultado_en: Mapped[str] = mapped_column(String(64), default="")

    event = relationship(
        "ReviewRequestEvent", back_populates="waveform"
    )


class AuditLog(db.Model):
    """Registro técnico de acciones del sistema y del worker."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity: Mapped[str | None] = mapped_column(String(80))
    meta: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    user = relationship("User")


class UserHistory(db.Model):
    """Trazabilidad de negocio de los cambios de cuentas de usuario."""

    __tablename__ = "user_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    username: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(64), index=True)
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    actor_username: Mapped[str | None] = mapped_column(String(80))
    meta: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    user = relationship("User", foreign_keys=[user_id])
    actor = relationship("User", foreign_keys=[actor_id])


class ReviewRequestHistory(db.Model):
    """Trazabilidad de negocio de las solicitudes de revisión.

    ``request_id`` es una copia estable sin clave foránea para conservar el
    historial cuando la solicitud se elimina.
    """

    __tablename__ = "review_request_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(Integer, index=True)
    job_id: Mapped[str | None] = mapped_column(String(36))
    source_id: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    actor_username: Mapped[str | None] = mapped_column(String(80))
    meta: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    actor = relationship("User", foreign_keys=[actor_id])


class EventCase(db.Model):
    """Caso persistente de un evento revisado a través de distintos trabajos."""

    __tablename__ = "event_cases"
    __table_args__ = (
        UniqueConstraint(
            "local_source_id",
            "local_source_event_id",
            name="uq_event_cases_local_identity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    local_source_id: Mapped[str | None] = mapped_column(
        String(64), index=True
    )
    local_source_event_id: Mapped[str | None] = mapped_column(
        String(128), index=True
    )
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    event_time: Mapped[str] = mapped_column(String(32), default="")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    depth_km: Mapped[float | None] = mapped_column(Float)
    magnitude: Mapped[float | None] = mapped_column(Float)
    original_analyst: Mapped[str] = mapped_column(String(80), default="")
    snapshot: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(24), default="abierto")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    episodes = relationship(
        "EventCaseEpisode",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="EventCaseEpisode.id",
    )
    observations = relationship(
        "EventCaseObservation",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="EventCaseObservation.id",
    )


class EventCaseEpisode(db.Model):
    """Episodio de revisión de un caso, asociado a una solicitud histórica."""

    __tablename__ = "event_case_episodes"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "request_event_id",
            name="uq_event_case_episodes_request_event",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("event_cases.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[int] = mapped_column(Integer, index=True)
    request_event_id: Mapped[int] = mapped_column(Integer)
    job_id: Mapped[str | None] = mapped_column(String(36), index=True)
    source_id: Mapped[str] = mapped_column(String(64))
    event_time: Mapped[str] = mapped_column(String(32), default="")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    depth_km: Mapped[float | None] = mapped_column(Float)
    magnitude: Mapped[float | None] = mapped_column(Float)
    analyst: Mapped[str] = mapped_column(String(80), default="")
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_by_username: Mapped[str | None] = mapped_column(String(80))
    assigned_to_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    assigned_to_username: Mapped[str | None] = mapped_column(String(80))
    request_status: Mapped[str | None] = mapped_column(String(20))
    episode_status: Mapped[str] = mapped_column(
        String(24), default="abierto"
    )
    reported_outcome: Mapped[str | None] = mapped_column(String(24))
    reported_parameters_changed: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    reported_unpublished: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    reported_updated_url: Mapped[str | None] = mapped_column(String(1000))
    reported_observation: Mapped[str | None] = mapped_column(Text)
    request_closing_note: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[dict | None] = mapped_column(JSON)
    opened_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    case = relationship("EventCase", back_populates="episodes")
    created_by = relationship("User", foreign_keys=[created_by_id])
    assigned_to = relationship("User", foreign_keys=[assigned_to_id])
    observations = relationship(
        "EventCaseObservation",
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EventCaseObservation.id",
    )


class EventCaseObservation(db.Model):
    """Resultado de verificar un caso contra un trabajo posterior."""

    __tablename__ = "event_case_observations"
    __table_args__ = (
        UniqueConstraint(
            "episode_id",
            "job_id",
            name="uq_event_case_observations_episode_job",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("event_cases.id", ondelete="CASCADE"), index=True
    )
    episode_id: Mapped[int] = mapped_column(
        ForeignKey("event_case_episodes.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[str] = mapped_column(String(36), index=True)
    verification_job_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    matched_method: Mapped[str | None] = mapped_column(String(32))
    observed_status: Mapped[str] = mapped_column(String(24))
    verification_status: Mapped[str] = mapped_column(String(24))
    before_snapshot: Mapped[dict | None] = mapped_column(JSON)
    observed_snapshot: Mapped[dict | None] = mapped_column(JSON)
    changes: Mapped[dict | None] = mapped_column(JSON)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    case = relationship("EventCase", back_populates="observations")
    episode = relationship("EventCaseEpisode", back_populates="observations")
