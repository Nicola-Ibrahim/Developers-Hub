"""Persist customer-owned VPS targets and encrypted management credentials."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3c7a91f4b2d8"
down_revision: str | Sequence[str] | None = "91d7c2a4e6f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customer_vps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("hostname", sa.String(length=253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=32), nullable=False),
        sa.Column("host_key_fingerprint", sa.String(length=52), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inspection", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("credential_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("credential_key_id", sa.String(length=100), nullable=True),
        sa.CheckConstraint("port BETWEEN 1 AND 65535", name="port_range"),
        sa.CheckConstraint("version >= 0", name="version_nonnegative"),
        sa.CheckConstraint(
            "(status = 'verified' AND verified_at IS NOT NULL AND inspection IS NOT NULL) OR "
            "(status IN ('pending_verification', 'disconnected') AND inspection IS NULL)",
            name="lifecycle_state",
        ),
        sa.CheckConstraint(
            "(status = 'disconnected' AND credential_ciphertext IS NULL "
            "AND credential_key_id IS NULL) OR "
            "(status <> 'disconnected' AND credential_ciphertext IS NOT NULL "
            "AND credential_key_id IS NOT NULL)",
            name="credential_lifecycle",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name", name="uq_customer_vps_name"),
    )
    op.create_index(
        "ix_customer_vps_organization_id", "customer_vps", ["organization_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_customer_vps_organization_id", table_name="customer_vps")
    op.drop_table("customer_vps")
