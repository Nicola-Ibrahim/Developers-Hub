"""Persist verified SSH host identities with accepted blueprint parameters."""

from collections.abc import Sequence

from alembic import op

revision: str = "a6b0d1e4c832"
down_revision: str | Sequence[str] | None = "9af2c17d3e50"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE project_onboardings AS onboarding "
        "SET parameters = onboarding.parameters || jsonb_build_object("
        "'development_host_key_fingerprint', development.host_key_fingerprint, "
        "'production_host_key_fingerprint', production.host_key_fingerprint) "
        "FROM customer_vps AS development, customer_vps AS production "
        "WHERE onboarding.parameters IS NOT NULL "
        "AND development.organization_id = onboarding.organization_id "
        "AND development.id = onboarding.development_server_id "
        "AND production.organization_id = onboarding.organization_id "
        "AND production.id = onboarding.production_server_id"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE project_onboardings "
        "SET parameters = parameters - 'development_host_key_fingerprint' "
        "- 'production_host_key_fingerprint' "
        "WHERE parameters IS NOT NULL"
    )
