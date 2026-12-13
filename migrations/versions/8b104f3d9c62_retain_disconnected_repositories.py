"""Retain disconnected repository identity and delivery history.

Revision ID: 8b104f3d9c62
Revises: 6f14c9a2b803
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8b104f3d9c62"
down_revision: str | Sequence[str] | None = "6f14c9a2b803"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "connected_repositories",
        sa.Column("connected", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("connected_repositories", "connected")
