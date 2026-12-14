"""Persist and schedule customer VPS verification operations."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4d8e2f6a1b93"
down_revision: str | Sequence[str] | None = "3c7a91f4b2d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint("uq_customer_vps_org_id", "customer_vps", ["organization_id", "id"])
    op.create_table(
        "customer_vps_verifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("server_id", sa.Uuid(), nullable=False),
        sa.Column("expected_server_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("dispatch_generation", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.CheckConstraint("attempts BETWEEN 0 AND 3", name="attempts_range"),
        sa.CheckConstraint("dispatch_generation >= 0", name="dispatch_generation_nonnegative"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="status_valid",
        ),
        sa.CheckConstraint("expected_server_version >= 0", name="server_version_nonnegative"),
        sa.CheckConstraint(
            "(status = 'running' AND claim_token IS NOT NULL AND claim_expires_at IS NOT NULL) "
            "OR (status <> 'running' AND claim_token IS NULL AND claim_expires_at IS NULL)",
            name="claim_state",
        ),
        sa.CheckConstraint(
            "(status IN ('succeeded', 'failed', 'cancelled') AND completed_at IS NOT NULL) OR "
            "(status IN ('pending', 'running') AND completed_at IS NULL)",
            name="completion_state",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "server_id"],
            ["customer_vps.organization_id", "customer_vps.id"],
            name="fk_customer_vps_verification_server",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_customer_vps_verifications_due",
        "customer_vps_verifications",
        ["next_attempt_at", "created_at"],
        postgresql_where=sa.text("status IN ('pending', 'running')"),
    )
    op.create_index(
        "uq_customer_vps_verification_active",
        "customer_vps_verifications",
        ["organization_id", "server_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("uq_customer_vps_verification_active", table_name="customer_vps_verifications")
    op.drop_index("ix_customer_vps_verifications_due", table_name="customer_vps_verifications")
    op.drop_table("customer_vps_verifications")
    op.drop_constraint("uq_customer_vps_org_id", "customer_vps", type_="unique")
