"""snapshot del evento en solicitudes de revisión

Revision ID: b6f1c8d2a4e7
Revises: a7c9e1f4b2d8
Create Date: 2026-11-30 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "b6f1c8d2a4e7"
down_revision = "a7c9e1f4b2d8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "review_request_events",
        sa.Column("fila", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_column("review_request_events", "fila")
