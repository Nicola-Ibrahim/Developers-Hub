"""Index active deployment counts by target.

Revision ID: 20b9d1c6a4ef
Revises: 1d98c3f6a072
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20b9d1c6a4ef"
down_revision: str | Sequence[str] | None = "1d98c3f6a072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_deployments_target_status",
        "deployments",
        ["target_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_deployments_target_status", table_name="deployments")
