"""Store bounded build output by immutable build generation.

Revision ID: c3f91a7e2b64
Revises: b1c6e8d4207a
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3f91a7e2b64"
down_revision: str | Sequence[str] | None = "b1c6e8d4207a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "build_execution_logs",
        sa.Column("build_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("generation >= 1", name="generation"),
        sa.CheckConstraint("octet_length(content) <= 65536", name="content_size"),
        sa.ForeignKeyConstraint(
            ["build_id"],
            ["builds.id"],
            ondelete="CASCADE",
            name="fk_build_execution_log_build",
        ),
        sa.PrimaryKeyConstraint("build_id"),
    )


def downgrade() -> None:
    op.drop_table("build_execution_logs")
