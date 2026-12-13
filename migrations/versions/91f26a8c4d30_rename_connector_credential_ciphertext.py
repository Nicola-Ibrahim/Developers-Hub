"""Rename connector token ciphertext to cover App installation credentials.

Revision ID: 91f26a8c4d30
Revises: d7a1f2c9b603
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "91f26a8c4d30"
down_revision: str | Sequence[str] | None = "d7a1f2c9b603"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_platform_connectors_credential_state"),
        "platform_connectors",
        type_="check",
    )
    op.alter_column(
        "platform_connectors",
        "access_token_ciphertext",
        new_column_name="credential_ciphertext",
    )
    op.create_check_constraint(
        op.f("ck_platform_connectors_credential_state"),
        "platform_connectors",
        "(connected AND octet_length(credential_ciphertext) > 0 AND credential_key_id <> '') "
        "OR (NOT connected AND octet_length(credential_ciphertext) = 0 "
        "AND credential_key_id = '')",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_platform_connectors_credential_state"),
        "platform_connectors",
        type_="check",
    )
    op.alter_column(
        "platform_connectors",
        "credential_ciphertext",
        new_column_name="access_token_ciphertext",
    )
    op.create_check_constraint(
        op.f("ck_platform_connectors_credential_state"),
        "platform_connectors",
        "(connected AND octet_length(access_token_ciphertext) > 0 AND credential_key_id <> '') "
        "OR (NOT connected AND octet_length(access_token_ciphertext) = 0 "
        "AND credential_key_id = '')",
    )
