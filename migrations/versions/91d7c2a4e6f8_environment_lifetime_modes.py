"""Distinguish persistent environment definitions from expiring previews."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91d7c2a4e6f8"
down_revision: str | Sequence[str] | None = "8d9f3c1a6b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_environments",
        sa.Column("lifetime", sa.String(length=20), nullable=False, server_default="ephemeral"),
    )
    op.alter_column("project_environments", "lifetime", server_default=None)
    op.drop_constraint(
        op.f("ck_project_environments_maximum_lifetime_seconds"),
        "project_environments",
        type_="check",
    )
    op.alter_column("project_environments", "maximum_lifetime_seconds", nullable=True)
    op.create_check_constraint(
        op.f("ck_project_environments_lifetime_policy"),
        "project_environments",
        "(lifetime = 'ephemeral' AND maximum_lifetime_seconds BETWEEN 1 AND 2592000) OR "
        "(lifetime = 'persistent' AND maximum_lifetime_seconds IS NULL)",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE project_environments SET lifetime = 'ephemeral', "
        "maximum_lifetime_seconds = COALESCE(maximum_lifetime_seconds, 86400)"
    )
    op.drop_constraint(
        op.f("ck_project_environments_lifetime_policy"),
        "project_environments",
        type_="check",
    )
    op.alter_column("project_environments", "maximum_lifetime_seconds", nullable=False)
    op.create_check_constraint(
        op.f("ck_project_environments_maximum_lifetime_seconds"),
        "project_environments",
        "maximum_lifetime_seconds BETWEEN 1 AND 2592000",
    )
    op.drop_column("project_environments", "lifetime")
