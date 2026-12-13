"""Constrain repository connectors to the same project.

Revision ID: c2f71d8a4b09
Revises: af21b7c9d630
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c2f71d8a4b09"
down_revision: str | Sequence[str] | None = "af21b7c9d630"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_connector_project_id", "platform_connectors", ["project_id", "id"]
    )
    op.drop_constraint(
        "fk_connected_repositories_connector_id_platform_connectors",
        "connected_repositories",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_repository_connector_project",
        "connected_repositories",
        "platform_connectors",
        ["project_id", "connector_id"],
        ["project_id", "id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_repository_connector_project", "connected_repositories", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_connected_repositories_connector_id_platform_connectors",
        "connected_repositories",
        "platform_connectors",
        ["connector_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("uq_connector_project_id", "platform_connectors", type_="unique")
