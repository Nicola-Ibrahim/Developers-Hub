"""Track preview build ownership and completion in environment instances.

Revision ID: 32c7e9f1a4b0
Revises: 20b9d1c6a4ef
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "32c7e9f1a4b0"
down_revision: str | Sequence[str] | None = "20b9d1c6a4ef"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("environment_instances", sa.Column("build_id", sa.Uuid(), nullable=True))
    op.add_column(
        "environment_instances",
        sa.Column("build_ready", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_build_readiness"),
        "environment_instances",
        "build_id IS NOT NULL OR build_ready = false",
    )
    op.drop_constraint(
        op.f("ck_environment_instances_status"), "environment_instances", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_status"),
        "environment_instances",
        "status IN ('requested','building','preparing','ready','failed','deleting','deleted')",
    )
    op.drop_constraint(
        op.f("ck_environment_instances_lifecycle_timestamps"),
        "environment_instances",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_lifecycle_timestamps"),
        "environment_instances",
        "(status IN ('requested','building','preparing','ready') AND completed_at IS NULL "
        "AND cleanup_requested_at IS NULL) OR "
        "(status = 'failed' AND cleanup_requested_at IS NULL AND completed_at >= created_at) OR "
        "(status = 'deleting' AND cleanup_requested_at IS NOT NULL AND completed_at IS NULL) OR "
        "(status = 'deleted' AND cleanup_requested_at IS NOT NULL "
        "AND completed_at >= cleanup_requested_at)",
    )
    op.create_foreign_key(
        op.f("fk_environment_instance_build"),
        "environment_instances",
        "builds",
        ["project_id", "build_id"],
        ["project_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        op.f("uq_environment_instance_build_id"), "environment_instances", ["build_id"]
    )


def downgrade() -> None:
    op.execute("UPDATE environment_instances SET status = 'requested' WHERE status = 'building'")
    op.drop_constraint(
        op.f("ck_environment_instances_build_readiness"),
        "environment_instances",
        type_="check",
    )
    op.drop_constraint(
        op.f("uq_environment_instance_build_id"), "environment_instances", type_="unique"
    )
    op.drop_constraint(
        op.f("fk_environment_instance_build"), "environment_instances", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("ck_environment_instances_status"), "environment_instances", type_="check"
    )
    op.drop_constraint(
        op.f("ck_environment_instances_lifecycle_timestamps"),
        "environment_instances",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_status"),
        "environment_instances",
        "status IN ('requested','preparing','ready','failed','deleting','deleted')",
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_lifecycle_timestamps"),
        "environment_instances",
        "(status IN ('requested','preparing','ready') AND completed_at IS NULL "
        "AND cleanup_requested_at IS NULL) OR "
        "(status = 'failed' AND cleanup_requested_at IS NULL AND completed_at >= created_at) OR "
        "(status = 'deleting' AND cleanup_requested_at IS NOT NULL AND completed_at IS NULL) OR "
        "(status = 'deleted' AND cleanup_requested_at IS NOT NULL "
        "AND completed_at >= cleanup_requested_at)",
    )
    op.drop_column("environment_instances", "build_ready")
    op.drop_column("environment_instances", "build_id")
