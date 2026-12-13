"""persist generation-fenced builds and their immutable OCI artifact

Revision ID: c6a902d813fe
Revises: 8c41d7a2e650
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6a902d813fe"
down_revision: str | Sequence[str] | None = "8c41d7a2e650"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_repository_project_id", "connected_repositories", ["project_id", "id"]
    )
    op.create_table(
        "builds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=False),
        sa.Column("source_commit_sha", sa.String(length=64), nullable=False),
        sa.Column("configuration_digest", sa.String(length=64), nullable=False),
        sa.Column("architecture", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_reference", sa.String(length=255), nullable=True),
        sa.Column("artifact_id", sa.Uuid(), nullable=True),
        sa.Column("artifact_registry", sa.String(length=255), nullable=True),
        sa.Column("artifact_repository", sa.String(length=512), nullable=True),
        sa.Column("artifact_digest", sa.String(length=71), nullable=True),
        sa.Column("artifact_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled')",
            name="status",
        ),
        sa.CheckConstraint(
            "generation >= 1 AND version >= 0 AND attempts >= 0",
            name="generation_attempts",
        ),
        sa.CheckConstraint(
            "source_commit_sha ~ '^([0-9a-f]{40}|[0-9a-f]{64})$'",
            name="source_commit_sha",
        ),
        sa.CheckConstraint("configuration_digest ~ '^[0-9a-f]{64}$'", name="configuration_digest"),
        sa.CheckConstraint("architecture ~ '^[a-z0-9_]{2,30}$'", name="architecture"),
        sa.CheckConstraint("target_id ~ '^[a-z0-9][a-z0-9_-]{0,99}$'", name="target_id"),
        sa.CheckConstraint(
            "artifact_digest IS NULL OR artifact_digest ~ '^sha256:[0-9a-f]{64}$'",
            name="artifact_digest",
        ),
        sa.CheckConstraint(
            "failure_code IS NULL OR failure_code ~ '^[a-z][a-z0-9_]{0,79}$'",
            name="failure_code",
        ),
        sa.CheckConstraint(
            "(status = 'succeeded' AND artifact_id IS NOT NULL AND artifact_digest IS NOT NULL "
            "AND artifact_registry IS NOT NULL AND artifact_repository IS NOT NULL "
            "AND artifact_created_at IS NOT NULL AND failure_code IS NULL) OR "
            "(status != 'succeeded' AND artifact_id IS NULL AND artifact_digest IS NULL "
            "AND artifact_registry IS NULL AND artifact_repository IS NULL "
            "AND artifact_created_at IS NULL)",
            name="artifact_lifecycle",
        ),
        sa.CheckConstraint(
            "(status = 'queued' AND started_at IS NULL AND completed_at IS NULL "
            "AND provider_reference IS NULL AND failure_code IS NULL) OR "
            "(status = 'running' AND started_at IS NOT NULL AND completed_at IS NULL "
            "AND provider_reference IS NOT NULL AND failure_code IS NULL) OR "
            "(status = 'succeeded' AND started_at IS NOT NULL AND completed_at IS NOT NULL "
            "AND provider_reference IS NOT NULL) OR "
            "(status = 'failed' AND started_at IS NOT NULL AND completed_at IS NOT NULL "
            "AND provider_reference IS NOT NULL AND failure_code IS NOT NULL) OR "
            "(status = 'cancelled' AND completed_at IS NOT NULL AND failure_code IS NULL)",
            name="lifecycle_state",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="RESTRICT", name="fk_builds_project_id"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "repository_id"],
            ["connected_repositories.project_id", "connected_repositories.id"],
            ondelete="RESTRICT",
            name="fk_build_project_repository",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_builds"),
    )
    op.create_index("ix_builds_project_created", "builds", ["project_id", "created_at"])
    op.create_index("ix_builds_repository_status", "builds", ["repository_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_builds_repository_status", table_name="builds")
    op.drop_index("ix_builds_project_created", table_name="builds")
    op.drop_table("builds")
    op.drop_constraint("uq_repository_project_id", "connected_repositories", type_="unique")
