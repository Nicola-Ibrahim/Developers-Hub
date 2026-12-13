"""Require a reason for failed resource lifecycle states.

Revision ID: ea2b41c9d630
Revises: d86f2a9c31b0
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "ea2b41c9d630"
down_revision: str | Sequence[str] | None = "d86f2a9c31b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Preserve preexisting failed rows while making their missing diagnostic
    # state explicit and valid under the strengthened aggregate invariant.
    op.execute(
        "UPDATE resources SET failure_code = 'legacy_failure' "
        "WHERE status IN ('failed', 'cleanup_failed') "
        "AND (failure_code IS NULL OR failure_code !~ '^[a-z][a-z0-9_]{0,79}$')"
    )
    op.execute(
        "UPDATE resources SET failure_code = 'legacy_failure' "
        "WHERE failure_code IS NOT NULL "
        "AND failure_code !~ '^[a-z][a-z0-9_]{0,79}$'"
    )
    op.create_check_constraint(
        op.f("ck_resources_failure_code"),
        "resources",
        "failure_code IS NULL OR failure_code ~ '^[a-z][a-z0-9_]{0,79}$'",
    )
    op.create_check_constraint(
        op.f("ck_resources_failure_state_reason"),
        "resources",
        "status NOT IN ('failed','cleanup_failed') OR failure_code IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_resources_failure_state_reason"), "resources", type_="check")
    op.drop_constraint(op.f("ck_resources_failure_code"), "resources", type_="check")
