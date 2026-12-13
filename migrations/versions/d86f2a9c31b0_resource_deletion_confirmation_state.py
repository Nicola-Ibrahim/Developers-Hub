"""Persist resource deletion confirmation as domain lifecycle state.

Revision ID: d86f2a9c31b0
Revises: c6a902d813fe
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d86f2a9c31b0"
down_revision: str | Sequence[str] | None = "c6a902d813fe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing deleted rows already represent a confirmed absence; assign the
    # migration observation time where older rows did not retain that timestamp.
    op.execute(
        "UPDATE resources SET deleted_at = CURRENT_TIMESTAMP "
        "WHERE status = 'deleted' AND deleted_at IS NULL"
    )
    op.execute("UPDATE resources SET deleted_at = NULL WHERE status <> 'deleted'")
    op.create_check_constraint(
        op.f("ck_resources_deleted_at_lifecycle"),
        "resources",
        "(status = 'deleted' AND deleted_at IS NOT NULL) OR "
        "(status <> 'deleted' AND deleted_at IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_resources_deleted_at_lifecycle"), "resources", type_="check")
