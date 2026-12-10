"""distinguish password setup invalidation from successful consumption

Revision ID: 8c41d7a2e650
Revises: 71e63b29f0c4
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c41d7a2e650"
down_revision: str | Sequence[str] | None = "5b91e430c2a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "password_setups",
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Successful consumption was only possible before expiry. Legacy rows whose
    # consumed_at is at or after expiry were written by invalidation instead.
    op.execute(
        "UPDATE password_setups "
        "SET invalidated_at = consumed_at, consumed_at = NULL "
        "WHERE consumed_at >= expires_at"
    )


def downgrade() -> None:
    # Invalid setup credentials are discarded on downgrade; calling them
    # consumed would fabricate a successful credential-use event.
    op.execute("DELETE FROM password_setups WHERE invalidated_at IS NOT NULL")
    op.drop_column("password_setups", "invalidated_at")
