"""normalizacion de columnas multivaluadas y JSON estructurados

Revision ID: c3f7a9d1e8b2
Revises: b6f1c8d2a4e7
Create Date: 2026-12-16 00:00:00.000000

"""

import json
import re

import sqlalchemy as sa
from alembic import op

revision = "c3f7a9d1e8b2"
down_revision = "b6f1c8d2a4e7"
branch_labels = None
depends_on = None


def _separar_alias(valor):
    return [
        parte.strip()
        for parte in re.split(r"[;,]", str(valor or ""))
        if parte.strip()
    ]


def _entero(valor) -> int:
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


def _lista_directas(valor):
    if isinstance(valor, str):
        try:
            valor = json.loads(valor)
        except ValueError:
            return [valor]
    if isinstance(valor, dict):
        return [valor]
    if isinstance(valor, list):
        return valor
    return []


def _lista_capacidades(valor):
    if isinstance(valor, dict):
        return list(valor.keys())
    if isinstance(valor, list):
        return valor
    if isinstance(valor, str):
        return [valor]
    return []


def upgrade():
    op.create_table(
        "user_analyst_aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("alias", sa.String(length=255), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "alias", name="uq_user_analyst_aliases_user_alias"
        ),
    )
    op.create_index(
        "ix_user_analyst_aliases_user_id",
        "user_analyst_aliases",
        ["user_id"],
    )

    op.create_table(
        "catalog_request_sources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("alias", sa.String(length=80), nullable=False),
        sa.Column("formato", sa.String(length=32), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["request_id"], ["catalog_requests.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "request_id",
            "source_id",
            name="uq_catalog_request_sources_request_source",
        ),
    )
    op.create_index(
        "ix_catalog_request_sources_request_id",
        "catalog_request_sources",
        ["request_id"],
    )

    op.create_table(
        "job_source_capabilities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_source_id", sa.Integer(), nullable=False),
        sa.Column("capability", sa.String(length=64), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_source_id"], ["job_sources.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "job_source_id",
            "capability",
            name="uq_job_source_capabilities_source_capability",
        ),
    )
    op.create_index(
        "ix_job_source_capabilities_job_source_id",
        "job_source_capabilities",
        ["job_source_id"],
    )

    op.create_table(
        "review_request_cc_recipients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["request_id"], ["review_requests.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "request_id",
            "email",
            name="uq_review_request_cc_recipients_request_email",
        ),
    )
    op.create_index(
        "ix_review_request_cc_recipients_request_id",
        "review_request_cc_recipients",
        ["request_id"],
    )

    op.create_table(
        "review_request_event_waveforms",
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("disponibles", sa.Integer(), nullable=False),
        sa.Column("consultadas", sa.Integer(), nullable=False),
        sa.Column("sin_datos", sa.Integer(), nullable=False),
        sa.Column("consultado_en", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"], ["review_request_events.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("event_id"),
    )

    bind = op.get_bind()

    usuarios = sa.table(
        "users",
        sa.column("id", sa.Integer),
        sa.column("analyst_aliases", sa.Text),
    )
    aliases = sa.table(
        "user_analyst_aliases",
        sa.column("user_id", sa.Integer),
        sa.column("alias", sa.String),
        sa.column("orden", sa.Integer),
    )
    for fila in bind.execute(sa.select(usuarios)).mappings():
        vistos = set()
        for limpio in _separar_alias(fila["analyst_aliases"]):
            if limpio in vistos or len(limpio) > 255:
                continue
            vistos.add(limpio)
            bind.execute(
                aliases.insert().values(
                    user_id=fila["id"],
                    alias=limpio,
                    orden=len(vistos) - 1,
                )
            )

    solicitudes = sa.table(
        "catalog_requests",
        sa.column("id", sa.String),
        sa.column("direct_sources", sa.JSON),
    )
    fuentes_directas = sa.table(
        "catalog_request_sources",
        sa.column("request_id", sa.String),
        sa.column("source_id", sa.String),
        sa.column("alias", sa.String),
        sa.column("formato", sa.String),
        sa.column("orden", sa.Integer),
    )
    for fila in bind.execute(sa.select(solicitudes)).mappings():
        vistos = set()
        for item in _lista_directas(fila["direct_sources"]):
            if isinstance(item, str):
                source_id, alias, formato = item.strip(), "", ""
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
            source_id = source_id[:64]
            if not source_id or source_id in vistos:
                continue
            vistos.add(source_id)
            bind.execute(
                fuentes_directas.insert().values(
                    request_id=fila["id"],
                    source_id=source_id,
                    alias=alias[:80],
                    formato=formato[:32],
                    orden=len(vistos) - 1,
                )
            )

    fuentes = sa.table(
        "job_sources",
        sa.column("id", sa.Integer),
        sa.column("capabilities", sa.JSON),
    )
    capacidades = sa.table(
        "job_source_capabilities",
        sa.column("job_source_id", sa.Integer),
        sa.column("capability", sa.String),
        sa.column("orden", sa.Integer),
    )
    for fila in bind.execute(sa.select(fuentes)).mappings():
        vistos = set()
        for item in _lista_capacidades(fila["capabilities"]):
            limpio = str(item or "").strip()[:64]
            if not limpio or limpio in vistos:
                continue
            vistos.add(limpio)
            bind.execute(
                capacidades.insert().values(
                    job_source_id=fila["id"],
                    capability=limpio,
                    orden=len(vistos) - 1,
                )
            )

    solicitudes_revision = sa.table(
        "review_requests",
        sa.column("id", sa.Integer),
        sa.column("email_cc", sa.Text),
    )
    copias = sa.table(
        "review_request_cc_recipients",
        sa.column("request_id", sa.Integer),
        sa.column("email", sa.String),
        sa.column("orden", sa.Integer),
    )
    for fila in bind.execute(sa.select(solicitudes_revision)).mappings():
        vistos = set()
        for limpio in _separar_alias(fila["email_cc"]):
            clave = limpio.casefold()
            if not limpio or clave in vistos or len(limpio) > 255:
                continue
            vistos.add(clave)
            bind.execute(
                copias.insert().values(
                    request_id=fila["id"],
                    email=limpio,
                    orden=len(vistos) - 1,
                )
            )

    eventos = sa.table(
        "review_request_events",
        sa.column("id", sa.Integer),
        sa.column("ondas", sa.JSON),
    )
    ondas = sa.table(
        "review_request_event_waveforms",
        sa.column("event_id", sa.Integer),
        sa.column("disponibles", sa.Integer),
        sa.column("consultadas", sa.Integer),
        sa.column("sin_datos", sa.Integer),
        sa.column("consultado_en", sa.String),
    )
    for fila in bind.execute(sa.select(eventos)).mappings():
        valor = fila["ondas"]
        if not isinstance(valor, dict) or not valor:
            continue
        bind.execute(
            ondas.insert().values(
                event_id=fila["id"],
                disponibles=_entero(valor.get("disponibles")),
                consultadas=_entero(valor.get("consultadas")),
                sin_datos=_entero(valor.get("sin_datos")),
                consultado_en=str(valor.get("consultado_en") or "")[:64],
            )
        )

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("analyst_aliases")
    with op.batch_alter_table("catalog_requests") as batch_op:
        batch_op.drop_column("direct_sources")
    with op.batch_alter_table("job_sources") as batch_op:
        batch_op.drop_column("capabilities")
    with op.batch_alter_table("review_requests") as batch_op:
        batch_op.drop_column("email_cc")
    with op.batch_alter_table("review_request_events") as batch_op:
        batch_op.drop_column("ondas")


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("analyst_aliases", sa.Text(), nullable=True)
        )
    with op.batch_alter_table("catalog_requests") as batch_op:
        batch_op.add_column(
            sa.Column("direct_sources", sa.JSON(), nullable=True)
        )
    with op.batch_alter_table("job_sources") as batch_op:
        batch_op.add_column(
            sa.Column("capabilities", sa.JSON(), nullable=True)
        )
    with op.batch_alter_table("review_requests") as batch_op:
        batch_op.add_column(
            sa.Column("email_cc", sa.Text(), nullable=True)
        )
    with op.batch_alter_table("review_request_events") as batch_op:
        batch_op.add_column(
            sa.Column("ondas", sa.JSON(), nullable=True)
        )

    bind = op.get_bind()

    aliases = sa.table(
        "user_analyst_aliases",
        sa.column("user_id", sa.Integer),
        sa.column("alias", sa.String),
        sa.column("orden", sa.Integer),
    )
    usuarios = sa.table(
        "users",
        sa.column("id", sa.Integer),
        sa.column("analyst_aliases", sa.Text),
    )
    agrupados = {}
    for fila in bind.execute(
        sa.select(aliases).order_by(aliases.c.user_id, aliases.c.orden)
    ).mappings():
        agrupados.setdefault(fila["user_id"], []).append(fila["alias"])
    for user_id, valores in agrupados.items():
        bind.execute(
            usuarios.update()
            .where(usuarios.c.id == user_id)
            .values(analyst_aliases=", ".join(valores) or None)
        )

    fuentes_directas = sa.table(
        "catalog_request_sources",
        sa.column("request_id", sa.String),
        sa.column("source_id", sa.String),
        sa.column("alias", sa.String),
        sa.column("formato", sa.String),
        sa.column("orden", sa.Integer),
    )
    solicitudes = sa.table(
        "catalog_requests",
        sa.column("id", sa.String),
        sa.column("direct_sources", sa.JSON),
    )
    agrupados = {}
    for fila in bind.execute(
        sa.select(fuentes_directas).order_by(
            fuentes_directas.c.request_id,
            fuentes_directas.c.orden,
        )
    ).mappings():
        agrupados.setdefault(fila["request_id"], []).append(
            {
                "id": fila["source_id"],
                "alias": fila["alias"] or "",
                "format": fila["formato"] or "",
            }
        )
    for request_id, valores in agrupados.items():
        bind.execute(
            solicitudes.update()
            .where(solicitudes.c.id == request_id)
            .values(direct_sources=valores or None)
        )

    capacidades = sa.table(
        "job_source_capabilities",
        sa.column("job_source_id", sa.Integer),
        sa.column("capability", sa.String),
        sa.column("orden", sa.Integer),
    )
    fuentes = sa.table(
        "job_sources",
        sa.column("id", sa.Integer),
        sa.column("capabilities", sa.JSON),
    )
    agrupados = {}
    for fila in bind.execute(
        sa.select(capacidades).order_by(
            capacidades.c.job_source_id,
            capacidades.c.orden,
        )
    ).mappings():
        agrupados.setdefault(fila["job_source_id"], []).append(
            fila["capability"]
        )
    for fuente_id, valores in agrupados.items():
        bind.execute(
            fuentes.update()
            .where(fuentes.c.id == fuente_id)
            .values(capabilities=valores or None)
        )

    copias = sa.table(
        "review_request_cc_recipients",
        sa.column("request_id", sa.Integer),
        sa.column("email", sa.String),
        sa.column("orden", sa.Integer),
    )
    solicitudes_revision = sa.table(
        "review_requests",
        sa.column("id", sa.Integer),
        sa.column("email_cc", sa.Text),
    )
    agrupados = {}
    for fila in bind.execute(
        sa.select(copias).order_by(
            copias.c.request_id, copias.c.orden
        )
    ).mappings():
        agrupados.setdefault(fila["request_id"], []).append(
            fila["email"]
        )
    for request_id, valores in agrupados.items():
        bind.execute(
            solicitudes_revision.update()
            .where(solicitudes_revision.c.id == request_id)
            .values(email_cc=", ".join(valores) or None)
        )

    ondas = sa.table(
        "review_request_event_waveforms",
        sa.column("event_id", sa.Integer),
        sa.column("disponibles", sa.Integer),
        sa.column("consultadas", sa.Integer),
        sa.column("sin_datos", sa.Integer),
        sa.column("consultado_en", sa.String),
    )
    eventos = sa.table(
        "review_request_events",
        sa.column("id", sa.Integer),
        sa.column("ondas", sa.JSON),
    )
    for fila in bind.execute(sa.select(ondas)).mappings():
        bind.execute(
            eventos.update()
            .where(eventos.c.id == fila["event_id"])
            .values(
                ondas={
                    "consultadas": fila["consultadas"],
                    "disponibles": fila["disponibles"],
                    "sin_datos": fila["sin_datos"],
                    "consultado_en": fila["consultado_en"] or "",
                }
            )
        )

    op.drop_table("review_request_event_waveforms")
    op.drop_index(
        "ix_review_request_cc_recipients_request_id",
        table_name="review_request_cc_recipients",
    )
    op.drop_table("review_request_cc_recipients")
    op.drop_index(
        "ix_job_source_capabilities_job_source_id",
        table_name="job_source_capabilities",
    )
    op.drop_table("job_source_capabilities")
    op.drop_index(
        "ix_catalog_request_sources_request_id",
        table_name="catalog_request_sources",
    )
    op.drop_table("catalog_request_sources")
    op.drop_index(
        "ix_user_analyst_aliases_user_id",
        table_name="user_analyst_aliases",
    )
    op.drop_table("user_analyst_aliases")
