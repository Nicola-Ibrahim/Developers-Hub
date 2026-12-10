"""Name the durable operation fence as a resource generation.

Revision ID: 5b91e430c2a1
Revises: 4f7c92d18a63
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "5b91e430c2a1"
down_revision: str | Sequence[str] | None = "4f7c92d18a63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_operations_attempt_revision"), "operations", type_="check")
    op.alter_column("operations", "resource_revision", new_column_name="resource_generation")
    op.create_check_constraint(
        op.f("ck_operations_attempt_generation"),
        "operations",
        "attempts >= 0 AND resource_generation >= 1",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_operations_attempt_generation"), "operations", type_="check")
    op.alter_column("operations", "resource_generation", new_column_name="resource_revision")
    op.create_check_constraint(
        op.f("ck_operations_attempt_revision"),
        "operations",
        "attempts >= 0 AND resource_revision >= 1",
    )
