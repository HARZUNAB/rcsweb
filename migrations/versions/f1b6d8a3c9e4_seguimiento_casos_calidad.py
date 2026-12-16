"""seguimiento de calidad: casos, episodios y observaciones

Revision ID: f1b6d8a3c9e4
Revises: d7a1c4e9b2f6
Create Date: 2026-12-16 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "f1b6d8a3c9e4"
down_revision = "d7a1c4e9b2f6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "event_cases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("local_source_id", sa.String(length=64), nullable=True),
        sa.Column(
            "local_source_event_id", sa.String(length=128), nullable=True
        ),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("event_time", sa.String(length=32), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("depth_km", sa.Float(), nullable=True),
        sa.Column("magnitude", sa.Float(), nullable=True),
        sa.Column("original_analyst", sa.String(length=80), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "local_source_id",
            "local_source_event_id",
            name="uq_event_cases_local_identity",
        ),
    )
    op.create_index(
        "ix_event_cases_source_id", "event_cases", ["source_id"]
    )
    op.create_index(
        "ix_event_cases_local_source_id",
        "event_cases",
        ["local_source_id"],
    )
    op.create_index(
        "ix_event_cases_local_source_event_id",
        "event_cases",
        ["local_source_event_id"],
    )
    op.create_index(
        "ix_event_cases_fingerprint", "event_cases", ["fingerprint"]
    )

    op.create_table(
        "event_case_episodes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("request_event_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=True),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("event_time", sa.String(length=32), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("depth_km", sa.Float(), nullable=True),
        sa.Column("magnitude", sa.Float(), nullable=True),
        sa.Column("analyst", sa.String(length=80), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_by_username", sa.String(length=80), nullable=True
        ),
        sa.Column("assigned_to_id", sa.Integer(), nullable=True),
        sa.Column(
            "assigned_to_username", sa.String(length=80), nullable=True
        ),
        sa.Column("request_status", sa.String(length=20), nullable=True),
        sa.Column("episode_status", sa.String(length=24), nullable=False),
        sa.Column("reported_outcome", sa.String(length=24), nullable=True),
        sa.Column(
            "reported_parameters_changed",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "reported_unpublished", sa.Boolean(), nullable=False
        ),
        sa.Column(
            "reported_updated_url", sa.String(length=1000), nullable=True
        ),
        sa.Column("reported_observation", sa.Text(), nullable=True),
        sa.Column("request_closing_note", sa.Text(), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=True),
        sa.Column(
            "opened_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "notified_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "closed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["event_cases.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["assigned_to_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "request_id",
            "request_event_id",
            name="uq_event_case_episodes_request_event",
        ),
    )
    op.create_index(
        "ix_event_case_episodes_case_id",
        "event_case_episodes",
        ["case_id"],
    )
    op.create_index(
        "ix_event_case_episodes_request_id",
        "event_case_episodes",
        ["request_id"],
    )
    op.create_index(
        "ix_event_case_episodes_job_id",
        "event_case_episodes",
        ["job_id"],
    )
    op.create_index(
        "ix_event_case_episodes_created_by_id",
        "event_case_episodes",
        ["created_by_id"],
    )
    op.create_index(
        "ix_event_case_episodes_assigned_to_id",
        "event_case_episodes",
        ["assigned_to_id"],
    )

    op.create_table(
        "event_case_observations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("episode_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column(
            "verification_job_created_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("matched_method", sa.String(length=32), nullable=True),
        sa.Column("observed_status", sa.String(length=24), nullable=False),
        sa.Column(
            "verification_status", sa.String(length=24), nullable=False
        ),
        sa.Column("before_snapshot", sa.JSON(), nullable=True),
        sa.Column("observed_snapshot", sa.JSON(), nullable=True),
        sa.Column("changes", sa.JSON(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column(
            "observed_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["event_cases.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["episode_id"],
            ["event_case_episodes.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "episode_id",
            "job_id",
            name="uq_event_case_observations_episode_job",
        ),
    )
    op.create_index(
        "ix_event_case_observations_case_id",
        "event_case_observations",
        ["case_id"],
    )
    op.create_index(
        "ix_event_case_observations_episode_id",
        "event_case_observations",
        ["episode_id"],
    )
    op.create_index(
        "ix_event_case_observations_job_id",
        "event_case_observations",
        ["job_id"],
    )


def downgrade():
    op.drop_index(
        "ix_event_case_observations_job_id",
        table_name="event_case_observations",
    )
    op.drop_index(
        "ix_event_case_observations_episode_id",
        table_name="event_case_observations",
    )
    op.drop_index(
        "ix_event_case_observations_case_id",
        table_name="event_case_observations",
    )
    op.drop_table("event_case_observations")
    op.drop_index(
        "ix_event_case_episodes_assigned_to_id",
        table_name="event_case_episodes",
    )
    op.drop_index(
        "ix_event_case_episodes_created_by_id",
        table_name="event_case_episodes",
    )
    op.drop_index(
        "ix_event_case_episodes_job_id",
        table_name="event_case_episodes",
    )
    op.drop_index(
        "ix_event_case_episodes_request_id",
        table_name="event_case_episodes",
    )
    op.drop_index(
        "ix_event_case_episodes_case_id",
        table_name="event_case_episodes",
    )
    op.drop_table("event_case_episodes")
    op.drop_index(
        "ix_event_cases_fingerprint", table_name="event_cases"
    )
    op.drop_index(
        "ix_event_cases_local_source_event_id",
        table_name="event_cases",
    )
    op.drop_index(
        "ix_event_cases_local_source_id", table_name="event_cases"
    )
    op.drop_index(
        "ix_event_cases_source_id", table_name="event_cases"
    )
    op.drop_table("event_cases")
