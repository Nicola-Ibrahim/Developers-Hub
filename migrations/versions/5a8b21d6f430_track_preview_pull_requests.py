"""Persist pull request identity for preview environment lifecycle handling.

Revision ID: 5a8b21d6f430
Revises: 32c7e9f1a4b0
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5a8b21d6f430"
down_revision: str | Sequence[str] | None = "32c7e9f1a4b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "environment_instances",
        sa.Column("pull_request_number", sa.Integer(), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_pull_request_identity"),
        "environment_instances",
        "pull_request_number IS NULL OR "
        "(pull_request_number > 0 AND build_id IS NOT NULL AND source_repository_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_environment_instances_pull_request_identity"),
        "environment_instances",
        type_="check",
    )
    op.drop_column("environment_instances", "pull_request_number")
