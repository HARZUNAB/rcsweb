"""historial de trazabilidad de usuarios y solicitudes de revision

Revision ID: d7a1c4e9b2f6
Revises: c3f7a9d1e8b2
Create Date: 2026-12-16 00:00:00.000000

"""

import json
import re

import sqlalchemy as sa
from alembic import op

revision = "d7a1c4e9b2f6"
down_revision = "c3f7a9d1e8b2"
branch_labels = None
depends_on = None

_ESTADO_POR_ACCION = {
    "revision.crear": "borrador",
    "revision.editar": "borrador",
    "revision.enviar": "notificada",
    "revision.notificar": "notificada",
    "revision.aceptar": "en_proceso",
    "revision.cerrar": "cerrada",
    "revision.descartar": "borrador",
}


def _meta_json(valor):
    if isinstance(valor, str):
        try:
            valor = json.loads(valor)
        except ValueError:
            return {"valor": valor}
    if isinstance(valor, dict) or valor is None:
        return valor
    return {"valor": valor}


def _review_id(entity):
    match = re.fullmatch(r"review:(\d+)", str(entity or "").strip())
    if not match:
        return None
    return int(match.group(1))


def upgrade():
    op.create_table(
        "user_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("username", sa.String(length=80), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_username", sa.String(length=80), nullable=True),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_user_history_user_id", "user_history", ["user_id"]
    )
    op.create_index(
        "ix_user_history_action", "user_history", ["action"]
    )
    op.create_index(
        "ix_user_history_actor_id", "user_history", ["actor_id"]
    )
    op.create_index(
        "ix_user_history_created_at", "user_history", ["created_at"]
    )

    op.create_table(
        "review_request_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=True),
        sa.Column("source_id", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=True),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_username", sa.String(length=80), nullable=True),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_review_request_history_request_id",
        "review_request_history",
        ["request_id"],
    )
    op.create_index(
        "ix_review_request_history_action",
        "review_request_history",
        ["action"],
    )
    op.create_index(
        "ix_review_request_history_actor_id",
        "review_request_history",
        ["actor_id"],
    )
    op.create_index(
        "ix_review_request_history_created_at",
        "review_request_history",
        ["created_at"],
    )

    bind = op.get_bind()
    usuarios = sa.table(
        "users",
        sa.column("id", sa.Integer),
        sa.column("username", sa.String),
    )
    por_id = {}
    por_username = {}
    for fila in bind.execute(sa.select(usuarios)).mappings():
        por_id[fila["id"]] = fila["username"]
        por_username[fila["username"]] = fila["id"]

    auditoria = sa.table(
        "audit_log",
        sa.column("id", sa.Integer),
        sa.column("user_id", sa.Integer),
        sa.column("action", sa.String),
        sa.column("entity", sa.String),
        sa.column("meta", sa.JSON),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    historial_usuarios = sa.table(
        "user_history",
        sa.column("user_id", sa.Integer),
        sa.column("username", sa.String),
        sa.column("action", sa.String),
        sa.column("actor_id", sa.Integer),
        sa.column("actor_username", sa.String),
        sa.column("meta", sa.JSON),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    historial_revisiones = sa.table(
        "review_request_history",
        sa.column("request_id", sa.Integer),
        sa.column("job_id", sa.String),
        sa.column("source_id", sa.String),
        sa.column("action", sa.String),
        sa.column("status", sa.String),
        sa.column("actor_id", sa.Integer),
        sa.column("actor_username", sa.String),
        sa.column("meta", sa.JSON),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )

    for fila in bind.execute(
        sa.select(auditoria).order_by(auditoria.c.id)
    ).mappings():
        action = str(fila["action"] or "")
        actor_id = fila["user_id"]
        actor_username = por_id.get(actor_id)
        meta = _meta_json(fila["meta"])

        if action.startswith("user."):
            username = str(fila["entity"] or "").strip()
            if not username:
                continue
            bind.execute(
                historial_usuarios.insert().values(
                    user_id=por_username.get(username),
                    username=username[:80],
                    action=action,
                    actor_id=actor_id,
                    actor_username=actor_username,
                    meta=meta,
                    created_at=fila["created_at"],
                )
            )
            continue

        request_id = _review_id(fila["entity"])
        if request_id is None:
            continue
        datos_meta = meta if isinstance(meta, dict) else {}
        job_id = datos_meta.get("job") or datos_meta.get("job_id") or ""
        source_id = (
            datos_meta.get("fuente")
            or datos_meta.get("source_id")
            or ""
        )
        status = (
            datos_meta.get("estado")
            or datos_meta.get("estado_previo")
            or _ESTADO_POR_ACCION.get(action)
        )
        bind.execute(
            historial_revisiones.insert().values(
                request_id=request_id,
                job_id=str(job_id)[:36] or None,
                source_id=str(source_id)[:64] or None,
                action=action,
                status=str(status)[:20] if status else None,
                actor_id=actor_id,
                actor_username=actor_username,
                meta=meta,
                created_at=fila["created_at"],
            )
        )


def downgrade():
    op.drop_index(
        "ix_review_request_history_created_at",
        table_name="review_request_history",
    )
    op.drop_index(
        "ix_review_request_history_actor_id",
        table_name="review_request_history",
    )
    op.drop_index(
        "ix_review_request_history_action",
        table_name="review_request_history",
    )
    op.drop_index(
        "ix_review_request_history_request_id",
        table_name="review_request_history",
    )
    op.drop_table("review_request_history")
    op.drop_index(
        "ix_user_history_created_at", table_name="user_history"
    )
    op.drop_index(
        "ix_user_history_actor_id", table_name="user_history"
    )
    op.drop_index(
        "ix_user_history_action", table_name="user_history"
    )
    op.drop_index(
        "ix_user_history_user_id", table_name="user_history"
    )
    op.drop_table("user_history")
