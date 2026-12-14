"""Bind every environment-scoped resource to its owning project.

Revision ID: 6ce4b5a2d109
Revises: b2d8e6a14c39
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6ce4b5a2d109"
down_revision: str | Sequence[str] | None = "b2d8e6a14c39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    invalid_rows = op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM resources AS resource "
            "JOIN project_environments AS environment "
            "ON environment.id = resource.environment_id "
            "WHERE environment.project_id <> resource.project_id)"
        )
    )
    if invalid_rows:
        raise RuntimeError(
            "Resources reference an environment from another project; "
            "repair these rows before adding tenant isolation constraints."
        )
    op.create_foreign_key(
        "fk_resource_project_environment",
        "resources",
        "project_environments",
        ["project_id", "environment_id"],
        ["project_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_resource_project_environment", "resources", type_="foreignkey")
