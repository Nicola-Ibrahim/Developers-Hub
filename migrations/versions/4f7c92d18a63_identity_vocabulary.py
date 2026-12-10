"""rename Identity tables and columns to standard domain terminology

Revision ID: 4f7c92d18a63
Revises: 91dc3a7b2f10
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "4f7c92d18a63"
down_revision: str | Sequence[str] | None = "91dc3a7b2f10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("users", "name", new_column_name="username")
    op.alter_column("users", "active", new_column_name="is_active")
    op.alter_column("users", "credential_version", new_column_name="security_version")
    op.execute(
        "ALTER TABLE users RENAME CONSTRAINT ck_users_credential_version_positive "
        "TO ck_users_security_version_positive"
    )
    op.execute("ALTER TABLE users RENAME CONSTRAINT uq_users_name TO uq_users_username")

    op.rename_table("browser_sessions", "sessions")
    op.alter_column("sessions", "credential_version", new_column_name="security_version")
    op.execute(
        "ALTER TABLE sessions RENAME CONSTRAINT ck_browser_sessions_version "
        "TO ck_sessions_security_version_positive"
    )
    op.execute(
        "ALTER TABLE sessions RENAME CONSTRAINT fk_browser_sessions_user_id_users "
        "TO fk_sessions_user_id_users"
    )
    op.execute(
        "ALTER TABLE sessions RENAME CONSTRAINT uq_browser_sessions_token_digest "
        "TO uq_sessions_token_digest"
    )
    op.execute("ALTER INDEX ix_browser_sessions_user_active RENAME TO ix_sessions_user_active")

    op.rename_table("browser_login_throttles", "login_throttles")
    op.alter_column("login_throttles", "failures", new_column_name="failed_attempts")
    op.execute(
        "ALTER TABLE login_throttles RENAME CONSTRAINT ck_browser_login_throttles_failures "
        "TO ck_login_throttles_failed_attempts"
    )
    op.execute(
        "ALTER TABLE login_throttles RENAME CONSTRAINT pk_browser_login_throttles "
        "TO pk_login_throttles"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE login_throttles RENAME CONSTRAINT ck_login_throttles_failed_attempts "
        "TO ck_browser_login_throttles_failures"
    )
    op.execute(
        "ALTER TABLE login_throttles RENAME CONSTRAINT pk_login_throttles "
        "TO pk_browser_login_throttles"
    )
    op.alter_column("login_throttles", "failed_attempts", new_column_name="failures")
    op.rename_table("login_throttles", "browser_login_throttles")

    op.execute("ALTER INDEX ix_sessions_user_active RENAME TO ix_browser_sessions_user_active")
    op.execute(
        "ALTER TABLE sessions RENAME CONSTRAINT uq_sessions_token_digest "
        "TO uq_browser_sessions_token_digest"
    )
    op.execute(
        "ALTER TABLE sessions RENAME CONSTRAINT fk_sessions_user_id_users "
        "TO fk_browser_sessions_user_id_users"
    )
    op.execute(
        "ALTER TABLE sessions RENAME CONSTRAINT ck_sessions_security_version_positive "
        "TO ck_browser_sessions_version"
    )
    op.alter_column("sessions", "security_version", new_column_name="credential_version")
    op.rename_table("sessions", "browser_sessions")

    op.execute("ALTER TABLE users RENAME CONSTRAINT uq_users_username TO uq_users_name")
    op.execute(
        "ALTER TABLE users RENAME CONSTRAINT ck_users_security_version_positive "
        "TO ck_users_credential_version_positive"
    )
    op.alter_column("users", "security_version", new_column_name="credential_version")
    op.alter_column("users", "is_active", new_column_name="active")
    op.alter_column("users", "username", new_column_name="name")
