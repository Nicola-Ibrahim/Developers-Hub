"""Persist the project policy for temporary environment lifetime.

Revision ID: d402e7a5f16c
Revises: 5ea31c9d4b20
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d402e7a5f16c"
down_revision: str | Sequence[str] | None = "5ea31c9d4b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_environments",
        sa.Column(
            "maximum_lifetime_seconds",
            sa.Integer(),
            nullable=False,
            server_default="86400",
        ),
    )
    op.create_check_constraint(
        op.f("ck_project_environments_maximum_lifetime_seconds"),
        "project_environments",
        "maximum_lifetime_seconds BETWEEN 1 AND 2592000",
    )
    op.alter_column("project_environments", "maximum_lifetime_seconds", server_default=None)


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_project_environments_maximum_lifetime_seconds"),
        "project_environments",
        type_="check",
    )
    op.drop_column("project_environments", "maximum_lifetime_seconds")
