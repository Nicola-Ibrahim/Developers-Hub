"""Bind idempotency records to resources and operations in the same project.

Revision ID: 91f0ca6d2e83
Revises: 6ce4b5a2d109
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91f0ca6d2e83"
down_revision: str | Sequence[str] | None = "6ce4b5a2d109"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    invalid_rows = op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM idempotency_records AS request "
            "JOIN resources AS resource ON resource.id = request.resource_id "
            "JOIN operations AS operation ON operation.id = request.operation_id "
            "WHERE request.project_id <> resource.project_id "
            "OR request.resource_id <> operation.resource_id)"
        )
    )
    if invalid_rows:
        raise RuntimeError(
            "Idempotency records reference a resource or operation from another project; "
            "repair these rows before adding tenant isolation constraints."
        )

    op.create_unique_constraint("uq_operation_resource_id", "operations", ["resource_id", "id"])
    op.create_foreign_key(
        "fk_idempotency_project_resource",
        "idempotency_records",
        "resources",
        ["project_id", "resource_id"],
        ["project_id", "id"],
    )
    op.create_foreign_key(
        "fk_idempotency_resource_operation",
        "idempotency_records",
        "operations",
        ["resource_id", "operation_id"],
        ["resource_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_idempotency_resource_operation", "idempotency_records", type_="foreignkey"
    )
    op.drop_constraint("fk_idempotency_project_resource", "idempotency_records", type_="foreignkey")
    op.drop_constraint("uq_operation_resource_id", "operations", type_="unique")
