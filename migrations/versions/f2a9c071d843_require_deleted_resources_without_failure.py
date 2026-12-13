"""Clear stale failures from confirmed deleted resources.

Revision ID: f2a9c071d843
Revises: 91f26a8c4d30
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f2a9c071d843"
down_revision: str | Sequence[str] | None = "91f26a8c4d30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Older cleanup transitions could retain the last provider error after
    # provider absence was confirmed. Match the current aggregate lifecycle.
    op.execute("UPDATE resources SET failure_code = NULL WHERE status = 'deleted'")
    op.create_check_constraint(
        op.f("ck_resources_deleted_failure_code"),
        "resources",
        "status != 'deleted' OR failure_code IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_resources_deleted_failure_code"), "resources", type_="check")
