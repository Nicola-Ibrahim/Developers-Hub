"""Persist the inspected source revision selected by hosting onboarding."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8b7d2f4c1a90"
down_revision: str | Sequence[str] | None = "5fd8a132c9e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "source_preparations",
        sa.Column("application_module", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "source_preparations",
        sa.Column("dependency_manifest_path", sa.String(length=255), nullable=True),
    )
    op.create_unique_constraint(
        "uq_source_preparations_project_id", "source_preparations", ["project_id", "id"]
    )
    op.add_column(
        "project_onboardings", sa.Column("source_preparation_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "project_onboardings", sa.Column("source_commit_sha", sa.String(length=64), nullable=True)
    )
    op.create_check_constraint(
        "source_revision_state",
        "project_onboardings",
        "(source_preparation_id IS NULL AND source_commit_sha IS NULL) OR "
        "(stage <> 'draft' AND source_preparation_id IS NOT NULL AND source_commit_sha ~ "
        "'^[0-9a-f]{40}([0-9a-f]{24})?$')",
    )
    op.create_foreign_key(
        "fk_onboarding_source_preparation_project",
        "project_onboardings",
        "source_preparations",
        ["project_id", "source_preparation_id"],
        ["project_id", "id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_onboarding_source_preparation_project", "project_onboardings", type_="foreignkey"
    )
    op.drop_constraint(
        "ck_project_onboardings_source_revision_state", "project_onboardings", type_="check"
    )
    op.drop_column("project_onboardings", "source_commit_sha")
    op.drop_column("project_onboardings", "source_preparation_id")
    op.drop_constraint("uq_source_preparations_project_id", "source_preparations", type_="unique")
    op.drop_column("source_preparations", "dependency_manifest_path")
    op.drop_column("source_preparations", "application_module")
