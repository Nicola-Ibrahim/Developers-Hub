"""Replace stored GitHub credentials with verified App installation identities."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ab41d9e05c22"
down_revision: str | Sequence[str] | None = ("8b7d2f4c1a90", "f38c1a7d9e20")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing credentials cannot be converted safely during a schema migration.
    # Mark all connectors and their repositories disconnected so customers must
    # complete the verified App authorization flow again.
    op.drop_constraint(
        "ck_platform_connectors_credential_state", "platform_connectors", type_="check"
    )
    op.execute("UPDATE connected_repositories SET connected = false")
    op.execute("UPDATE platform_connectors SET connected = false")
    op.drop_constraint("uq_project_connector_account", "platform_connectors", type_="unique")
    op.alter_column("platform_connectors", "external_account_id", new_column_name="account_login")
    op.drop_column("platform_connectors", "credential_ciphertext")
    op.drop_column("platform_connectors", "credential_key_id")
    op.add_column(
        "platform_connectors", sa.Column("installation_id", sa.BigInteger(), nullable=True)
    )
    op.add_column("platform_connectors", sa.Column("account_id", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_platform_connectors_installation_identity",
        "platform_connectors",
        "(connected AND installation_id > 0 AND account_id > 0) OR "
        "(NOT connected AND installation_id IS NULL)",
    )
    op.create_unique_constraint(
        "uq_project_connector_installation",
        "platform_connectors",
        ["project_id", "provider", "installation_id"],
    )
    op.create_unique_constraint(
        "uq_project_connector_account_id",
        "platform_connectors",
        ["project_id", "provider", "account_id"],
    )
    op.create_table(
        "github_connection_attempts",
        sa.Column("state_digest", sa.String(64), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pkce_challenge", sa.String(128), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=True),
        sa.Column("account_id", sa.BigInteger(), nullable=True),
        sa.Column("account_login", sa.String(255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('install', 'authorize', 'verifying_installation', "
            "'verifying_user', 'rejected')",
            name="ck_github_connection_attempts_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("github_connection_attempts")
    op.drop_constraint("uq_project_connector_account_id", "platform_connectors", type_="unique")
    op.drop_constraint("uq_project_connector_installation", "platform_connectors", type_="unique")
    op.drop_constraint(
        "ck_platform_connectors_installation_identity", "platform_connectors", type_="check"
    )
    op.drop_column("platform_connectors", "account_id")
    op.drop_column("platform_connectors", "installation_id")
    op.alter_column("platform_connectors", "account_login", new_column_name="external_account_id")
    op.add_column(
        "platform_connectors",
        sa.Column("credential_key_id", sa.String(100), nullable=False, server_default=""),
    )
    op.add_column(
        "platform_connectors",
        sa.Column("credential_ciphertext", sa.LargeBinary(), nullable=False, server_default=b""),
    )
    op.create_unique_constraint(
        "uq_project_connector_account",
        "platform_connectors",
        ["project_id", "provider", "external_account_id"],
    )
    op.create_check_constraint(
        "ck_platform_connectors_credential_state",
        "platform_connectors",
        "(connected AND octet_length(credential_ciphertext) > 0 AND credential_key_id <> '') "
        "OR (NOT connected AND octet_length(credential_ciphertext) = 0 AND credential_key_id = '')",
    )
