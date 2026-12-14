"""Pin service configuration revisions on accepted builds."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8d9f3c1a6b27"
down_revision: str | Sequence[str] | None = "72f1c84bd609"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("builds", sa.Column("service_id", sa.Uuid(), nullable=True))
    op.add_column(
        "builds", sa.Column("service_configuration_revision", sa.Integer(), nullable=True)
    )
    op.add_column(
        "builds",
        sa.Column(
            "service_configuration",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "ck_builds_service_configuration_state",
        "builds",
        "(service_id IS NULL AND service_configuration_revision IS NULL "
        "AND service_configuration IS NULL) OR "
        "(service_id IS NOT NULL AND service_configuration_revision >= 1 "
        "AND service_configuration IS NOT NULL)",
    )
    op.create_foreign_key(
        "fk_build_service_configuration",
        "builds",
        "services",
        ["project_id", "service_id", "repository_id"],
        ["project_id", "id", "repository_id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_build_service_configuration", "builds", type_="foreignkey")
    op.drop_constraint("ck_builds_service_configuration_state", "builds", type_="check")
    op.drop_column("builds", "service_configuration")
    op.drop_column("builds", "service_configuration_revision")
    op.drop_column("builds", "service_id")
