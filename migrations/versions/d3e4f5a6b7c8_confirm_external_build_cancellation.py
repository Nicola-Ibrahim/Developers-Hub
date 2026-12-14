"""Persist confirmation of customer workflow build cancellation."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d3e4f5a6b7c8"
down_revision: str | Sequence[str] | None = "c2d3e4f5a6b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "builds",
        sa.Column("external_cancel_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "external_cancel_confirmation",
        "builds",
        "external_cancel_confirmed_at IS NULL OR (status = 'cancelled' AND "
        "execution_strategy = 'customer_github_actions' AND started_at IS NOT NULL AND "
        "external_cancel_confirmed_at >= completed_at)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_builds_external_cancel_confirmation", "builds", type_="check")
    op.drop_column("builds", "external_cancel_confirmed_at")
