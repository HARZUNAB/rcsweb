"""notificaciones y destinatarios de revisión

Revision ID: a9f4c7e2b1d6
Revises: f1b6d8a3c9e4
Create Date: 2026-12-19 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "a9f4c7e2b1d6"
down_revision = "f1b6d8a3c9e4"
branch_labels = None
depends_on = None


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _backfill(bind):
    req = sa.table(
        "review_requests",
        sa.column("id", sa.Integer),
        sa.column("created_by_id", sa.Integer),
        sa.column("assigned_to_id", sa.Integer),
        sa.column("status", sa.String),
        sa.column("email_to", sa.String),
        sa.column("email_attach_report", sa.Boolean),
        sa.column("email_sent_at", sa.DateTime(timezone=True)),
        sa.column("email_skipped", sa.Boolean),
        sa.column("email_error", sa.Text),
        sa.column("notified_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    users = sa.table(
        "users",
        sa.column("id", sa.Integer),
        sa.column("email", sa.String),
    )
    history = sa.table(
        "review_request_history",
        sa.column("id", sa.Integer),
        sa.column("request_id", sa.Integer),
        sa.column("action", sa.String),
        sa.column("actor_id", sa.Integer),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    cc = sa.table(
        "review_request_cc_recipients",
        sa.column("id", sa.Integer),
        sa.column("request_id", sa.Integer),
        sa.column("email", sa.String),
        sa.column("orden", sa.Integer),
    )
    notifs = sa.table(
        "review_request_notifications",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.column("request_id", sa.Integer),
        sa.column("sender_id", sa.Integer),
        sa.column("channel", sa.String),
        sa.column("status", sa.String),
        sa.column("attach_report", sa.Boolean),
        sa.column("message_id", sa.String),
        sa.column("sent_at", sa.DateTime(timezone=True)),
        sa.column("error", sa.Text),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    recips = sa.table(
        "review_request_notification_recipients",
        sa.column("notification_id", sa.Integer),
        sa.column("user_id", sa.Integer),
        sa.column("email", sa.String),
        sa.column("kind", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )

    emails_por_id = {
        uid: _texto(email)
        for uid, email in bind.execute(sa.select(users.c.id, users.c.email))
        if _texto(email)
    }
    ids_por_email = {
        email.casefold(): uid for uid, email in emails_por_id.items()
    }
    solicitudes = (
        bind.execute(
            sa.select(
                req.c.id,
                req.c.created_by_id,
                req.c.assigned_to_id,
                req.c.status,
                req.c.email_to,
                req.c.email_attach_report,
                req.c.email_sent_at,
                req.c.email_skipped,
                req.c.email_error,
                req.c.notified_at,
                req.c.created_at,
            ).where(
                sa.or_(
                    req.c.status.in_(
                        ("notificada", "en_proceso", "cerrada")
                    ),
                    req.c.email_sent_at.is_not(None),
                    req.c.email_skipped.is_(True),
                )
            )
        )
        .mappings()
        .all()
    )
    for fila in solicitudes:
        rid = fila["id"]
        sender_id = bind.execute(
            sa.select(history.c.actor_id)
            .where(
                history.c.request_id == rid,
                history.c.action.in_(
                    ("revision.enviar", "revision.notificar")
                ),
                history.c.actor_id.is_not(None),
            )
            .order_by(history.c.created_at.desc(), history.c.id.desc())
            .limit(1)
        ).scalar()
        if sender_id is None:
            sender_id = fila["created_by_id"]

        if fila["email_sent_at"] is not None:
            estado = "enviado"
            error = None
        elif bool(fila["email_skipped"]):
            estado = "omitido"
            error = None
        elif _texto(fila["email_error"]):
            estado = "error"
            error = _texto(fila["email_error"])
        else:
            estado = "error"
            error = "Sin registro de envío"

        sent_at = fila["email_sent_at"]
        created_at = (
            sent_at
            or fila["notified_at"]
            or fila["created_at"]
            or sa.func.now()
        )
        notification_id = bind.execute(
            notifs.insert()
            .values(
                request_id=rid,
                sender_id=sender_id,
                channel="correo",
                status=estado,
                attach_report=bool(fila["email_attach_report"]),
                message_id=None,
                sent_at=sent_at,
                error=error,
                created_at=created_at,
            )
            .returning(notifs.c.id)
        ).scalar_one()
        if estado == "omitido":
            continue

        vistos: set[tuple[str, str]] = set()

        def agregar(correo: str, kind: str, user_id=None):
            limpio = _texto(correo)
            clave = (kind, limpio.casefold())
            if not limpio or clave in vistos:
                return
            if kind == "bcc" and any(
                existente.casefold() == limpio.casefold()
                for _, existente in vistos
            ):
                return
            vistos.add(clave)
            if user_id is None:
                user_id = ids_por_email.get(limpio.casefold())
            bind.execute(
                recips.insert().values(
                    notification_id=notification_id,
                    user_id=user_id,
                    email=limpio,
                    kind=kind,
                    created_at=created_at,
                )
            )

        to = _texto(fila["email_to"]) or emails_por_id.get(
            fila["assigned_to_id"], ""
        )
        if to:
            asignado_id = fila["assigned_to_id"]
            if asignado_id is None:
                asignado_id = ids_por_email.get(to.casefold())
            agregar(to, "to", asignado_id)
        copias = bind.execute(
            sa.select(cc.c.email)
            .where(cc.c.request_id == rid)
            .order_by(cc.c.orden, cc.c.id)
        ).scalars().all()
        for correo in copias:
            agregar(correo, "cc")
        sender_email = emails_por_id.get(sender_id, "")
        if sender_email:
            agregar(sender_email, "bcc", sender_id)


def upgrade():
    op.create_table(
        "review_request_notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=True),
        sa.Column(
            "channel",
            sa.String(length=20),
            nullable=False,
            server_default="correo",
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="error",
        ),
        sa.Column(
            "attach_report",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("message_id", sa.String(length=255), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["request_id"], ["review_requests.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_review_request_notifications_request_id",
        "review_request_notifications",
        ["request_id"],
    )
    op.create_index(
        "ix_review_request_notifications_sender_id",
        "review_request_notifications",
        ["sender_id"],
    )
    op.create_index(
        "ix_review_request_notifications_status",
        "review_request_notifications",
        ["status"],
    )

    op.create_table(
        "review_request_notification_recipients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("notification_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["review_request_notifications.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "notification_id",
            "kind",
            "email",
            name="uq_review_request_notification_recipients_kind_email",
        ),
    )
    op.create_index(
        "ix_review_request_notification_recipients_notification_id",
        "review_request_notification_recipients",
        ["notification_id"],
    )
    op.create_index(
        "ix_review_request_notification_recipients_user_id",
        "review_request_notification_recipients",
        ["user_id"],
    )

    _backfill(op.get_bind())


def downgrade():
    op.drop_index(
        "ix_review_request_notification_recipients_user_id",
        table_name="review_request_notification_recipients",
    )
    op.drop_index(
        "ix_review_request_notification_recipients_notification_id",
        table_name="review_request_notification_recipients",
    )
    op.drop_table("review_request_notification_recipients")
    op.drop_index(
        "ix_review_request_notifications_status",
        table_name="review_request_notifications",
    )
    op.drop_index(
        "ix_review_request_notifications_sender_id",
        table_name="review_request_notifications",
    )
    op.drop_index(
        "ix_review_request_notifications_request_id",
        table_name="review_request_notifications",
    )
    op.drop_table("review_request_notifications")
