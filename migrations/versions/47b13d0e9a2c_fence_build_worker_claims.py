"""fence build workers and recover expired execution claims

Revision ID: 47b13d0e9a2c
Revises: d402e7a5f16c
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "47b13d0e9a2c"
down_revision: str | Sequence[str] | None = "d402e7a5f16c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("builds", sa.Column("claim_token", sa.Uuid(), nullable=True))
    op.add_column(
        "builds", sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        "UPDATE builds SET claim_token = gen_random_uuid(), "
        "claim_expires_at = started_at + interval '1 second' WHERE status = 'running'"
    )
    op.create_check_constraint(
        "worker_claim_state",
        "builds",
        "(status = 'running' AND claim_token IS NOT NULL AND claim_expires_at IS NOT NULL) "
        "OR (status != 'running' AND claim_token IS NULL AND claim_expires_at IS NULL)",
    )
    op.create_check_constraint(
        "worker_claim_expiry",
        "builds",
        "claim_expires_at IS NULL OR claim_expires_at > started_at",
    )
    op.create_index("ix_builds_status_claim_expiry", "builds", ["status", "claim_expires_at"])


def downgrade() -> None:
    op.drop_index("ix_builds_status_claim_expiry", table_name="builds")
    op.drop_constraint("worker_claim_expiry", "builds", type_="check")
    op.drop_constraint("worker_claim_state", "builds", type_="check")
    op.drop_column("builds", "claim_expires_at")
    op.drop_column("builds", "claim_token")
