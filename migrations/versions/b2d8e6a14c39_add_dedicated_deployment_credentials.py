"""Store a separate SSH identity for customer application deployments."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2d8e6a14c39"
down_revision: str | Sequence[str] | None = "af7c3019e2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "customer_vps",
        sa.Column("deployment_credential_ciphertext", sa.LargeBinary(), nullable=True),
    )
    op.add_column(
        "customer_vps",
        sa.Column("deployment_credential_key_id", sa.String(length=100), nullable=True),
    )
    op.drop_constraint(op.f("ck_customer_vps_credential_lifecycle"), "customer_vps", type_="check")
    op.create_check_constraint(
        op.f("ck_customer_vps_credential_lifecycle"),
        "customer_vps",
        "(status = 'disconnected' AND credential_ciphertext IS NULL "
        "AND credential_key_id IS NULL AND deployment_credential_ciphertext IS NULL "
        "AND deployment_credential_key_id IS NULL) OR "
        "(status <> 'disconnected' AND credential_ciphertext IS NOT NULL "
        "AND credential_key_id IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f("ck_customer_vps_deployment_credential_pair"),
        "customer_vps",
        "(deployment_credential_ciphertext IS NULL AND "
        "deployment_credential_key_id IS NULL) OR "
        "(deployment_credential_ciphertext IS NOT NULL AND "
        "deployment_credential_key_id IS NOT NULL)",
    )
    op.add_column(
        "customer_vps_configurations",
        sa.Column("deployment_public_key", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("customer_vps_configurations", "deployment_public_key")
    op.drop_constraint(
        op.f("ck_customer_vps_deployment_credential_pair"), "customer_vps", type_="check"
    )
    op.drop_constraint(op.f("ck_customer_vps_credential_lifecycle"), "customer_vps", type_="check")
    op.create_check_constraint(
        op.f("ck_customer_vps_credential_lifecycle"),
        "customer_vps",
        "(status = 'disconnected' AND credential_ciphertext IS NULL "
        "AND credential_key_id IS NULL) OR "
        "(status <> 'disconnected' AND credential_ciphertext IS NOT NULL "
        "AND credential_key_id IS NOT NULL)",
    )
    op.drop_column("customer_vps", "deployment_credential_key_id")
    op.drop_column("customer_vps", "deployment_credential_ciphertext")
