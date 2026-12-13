"""Retain disconnected connectors and revoke their stored provider credentials.

Revision ID: 6f14c9a2b803
Revises: 47b13d0e9a2c
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6f14c9a2b803"
down_revision: str | Sequence[str] | None = "47b13d0e9a2c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_connectors",
        sa.Column("connected", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_platform_connectors_credential_state"),
        "platform_connectors",
        "(connected AND octet_length(access_token_ciphertext) > 0 AND credential_key_id <> '') "
        "OR (NOT connected AND octet_length(access_token_ciphertext) = 0 "
        "AND credential_key_id = '')",
    )


def downgrade() -> None:
    bind = op.get_bind()
    disconnected = bind.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM platform_connectors WHERE NOT connected)")
    )
    if disconnected:
        raise RuntimeError(
            "Disconnected connector credentials were revoked and cannot be restored by downgrade."
        )
    op.drop_constraint(
        op.f("ck_platform_connectors_credential_state"), "platform_connectors", type_="check"
    )
    op.drop_column("platform_connectors", "connected")
