"""Store bounded deployment container output by deployment generation.

Revision ID: d7a1f2c9b603
Revises: c3f91a7e2b64
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7a1f2c9b603"
down_revision: str | Sequence[str] | None = "c3f91a7e2b64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "deployment_execution_logs",
        sa.Column("deployment_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.CheckConstraint("generation >= 1", name="positive_generation"),
        sa.CheckConstraint("octet_length(content) <= 65536", name="bounded_content"),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            ondelete="CASCADE",
            name="fk_deployment_execution_log_deployment",
        ),
        sa.PrimaryKeyConstraint("deployment_id"),
    )


def downgrade() -> None:
    op.drop_table("deployment_execution_logs")
