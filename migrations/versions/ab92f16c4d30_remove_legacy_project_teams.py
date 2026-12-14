"""Remove legacy team ownership and project registration state.

Revision ID: ab92f16c4d30
Revises: 91f0ca6d2e83
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ab92f16c4d30"
down_revision: str | Sequence[str] | None = "91f0ca6d2e83"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("fk_project_owning_team_organization", "projects", type_="foreignkey")
    op.drop_column("projects", "owning_team_id")
    op.drop_column("projects", "owning_team_name")
    op.drop_column("projects", "configured")
    op.drop_table("teams")


def downgrade() -> None:
    op.create_table(
        "teams",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_teams"),
        sa.UniqueConstraint("organization_id", "name", name="uq_team_organization_name"),
        sa.UniqueConstraint("organization_id", "id", name="uq_team_organization_id"),
    )
    op.add_column(
        "projects", sa.Column("configured", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("projects", sa.Column("owning_team_name", sa.String(length=100), nullable=True))
    op.add_column("projects", sa.Column("owning_team_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_project_owning_team_organization",
        "projects",
        "teams",
        ["organization_id", "owning_team_id"],
        ["organization_id", "id"],
    )
    op.alter_column("projects", "configured", server_default=None)
