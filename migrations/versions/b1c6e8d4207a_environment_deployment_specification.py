"""Persist accepted preview deployment configuration.

Revision ID: b1c6e8d4207a
Revises: 9c47e1a2d806
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b1c6e8d4207a"
down_revision: str | Sequence[str] | None = "9c47e1a2d806"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "environment_instances",
        sa.Column("deployment_specification", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("environment_instances", "deployment_specification")
