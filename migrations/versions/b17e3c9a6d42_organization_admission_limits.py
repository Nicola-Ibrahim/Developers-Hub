"""Persist configurable tenant project and member admission caps.

Revision ID: b17e3c9a6d42
Revises: a6b0d1e4c832
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b17e3c9a6d42"
down_revision: str | Sequence[str] | None = "a6b0d1e4c832"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("max_projects", sa.Integer(), nullable=True))
    op.add_column("organizations", sa.Column("max_members", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_organizations_max_projects"),
        "organizations",
        "max_projects IS NULL OR max_projects >= 1",
    )
    op.create_check_constraint(
        op.f("ck_organizations_max_members"),
        "organizations",
        "max_members IS NULL OR max_members >= 1",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_organizations_max_members"), "organizations", type_="check")
    op.drop_constraint(op.f("ck_organizations_max_projects"), "organizations", type_="check")
    op.drop_column("organizations", "max_members")
    op.drop_column("organizations", "max_projects")
