"""Persist deployment worker claims for fenced asynchronous execution.

Revision ID: 1d98c3f6a072
Revises: c2f71d8a4b09
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1d98c3f6a072"
down_revision: str | Sequence[str] | None = "c2f71d8a4b09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("deployments", sa.Column("claim_token", sa.Uuid(), nullable=True))
    op.add_column(
        "deployments",
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE deployments SET claim_token = gen_random_uuid(), "
        "claim_expires_at = CASE WHEN created_at < now() - interval '1 second' "
        "THEN now() - interval '1 second' ELSE created_at + interval '1 second' END "
        "WHERE status IN ('deploying','verifying','deleting')"
    )
    op.create_check_constraint(
        "worker_claim",
        "deployments",
        "(status <> 'deploying' AND claim_token IS NULL AND claim_expires_at IS NULL) OR "
        "(claim_token IS NOT NULL AND claim_expires_at IS NOT NULL AND "
        "status IN ('deploying','verifying','deleting'))",
    )
    op.create_check_constraint(
        "claim_timeline",
        "deployments",
        "claim_expires_at IS NULL OR claim_expires_at > created_at",
    )


def downgrade() -> None:
    op.drop_constraint("ck_deployments_claim_timeline", "deployments", type_="check")
    op.drop_constraint("ck_deployments_worker_claim", "deployments", type_="check")
    op.drop_column("deployments", "claim_expires_at")
    op.drop_column("deployments", "claim_token")
