"""Persist preview database dependency intent.

Revision ID: 9c47e1a2d806
Revises: 5a8b21d6f430
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9c47e1a2d806"
down_revision: str | Sequence[str] | None = "5a8b21d6f430"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "environment_instances",
        sa.Column("database_version", sa.String(length=10), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_environment_instances_database_version"),
        "environment_instances",
        "database_version IS NULL OR database_version ~ '^[0-9]{1,3}(\\.[0-9]{1,3})?$'",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_environment_instances_database_version"),
        "environment_instances",
        type_="check",
    )
    op.drop_column("environment_instances", "database_version")
