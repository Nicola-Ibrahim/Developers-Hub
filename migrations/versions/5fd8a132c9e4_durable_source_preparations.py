"""Persist bounded source inspections and fence worker retries."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5fd8a132c9e4"
down_revision: str | Sequence[str] | None = "47b2c8a9d013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_preparations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("requested_ref", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inspection", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.CheckConstraint(
            "generation >= 1 AND version >= 0 AND attempts BETWEEN 0 AND 3",
            name="counter_state",
        ),
        sa.CheckConstraint(
            "(status = 'running' AND claim_token IS NOT NULL AND claim_expires_at IS NOT NULL) "
            "OR (status <> 'running' AND claim_token IS NULL AND claim_expires_at IS NULL)",
            name="claim_state",
        ),
        sa.CheckConstraint(
            "(status = 'succeeded' AND inspection IS NOT NULL) "
            "OR (status <> 'succeeded' AND inspection IS NULL)",
            name="inspection_state",
        ),
        sa.CheckConstraint(
            "(status IN ('succeeded', 'failed', 'cancelled') AND completed_at IS NOT NULL) "
            "OR (status IN ('pending', 'running') AND completed_at IS NULL)",
            name="completion_state",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "repository_id"],
            ["connected_repositories.project_id", "connected_repositories.id"],
            name="fk_source_preparation_repository_project",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_preparations"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="status_value",
        ),
    )
    op.create_index(
        "ix_source_preparations_project_created",
        "source_preparations",
        ["project_id", "created_at"],
    )
    op.create_index(
        "uq_source_preparations_active_repository",
        "source_preparations",
        ["project_id", "repository_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("uq_source_preparations_active_repository", table_name="source_preparations")
    op.drop_index("ix_source_preparations_project_created", table_name="source_preparations")
    op.drop_table("source_preparations")
