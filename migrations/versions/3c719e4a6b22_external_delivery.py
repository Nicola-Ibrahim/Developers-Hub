"""remove internal application delivery and bind GitHub credentials to connectors

Revision ID: 3c719e4a6b22
Revises: 8d72ac019e40
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3c719e4a6b22"
down_revision: str | Sequence[str] | None = "8d72ac019e40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if not op.get_context().as_sql:
        connection = op.get_bind()
        existing_connectors = connection.scalar(
            sa.text("SELECT EXISTS (SELECT 1 FROM platform_connectors)")
        )
        if existing_connectors:
            raise RuntimeError(
                "Connector rows exist without encrypted credentials; export and reconnect them "
                "before migration."
            )

    op.drop_column("platform_connectors", "credential_reference")
    op.add_column(
        "platform_connectors",
        sa.Column("access_token_ciphertext", sa.LargeBinary(), nullable=False),
    )
    op.add_column(
        "platform_connectors",
        sa.Column("credential_key_id", sa.String(length=100), nullable=False),
    )
    op.drop_constraint(
        op.f("ck_platform_connectors_provider"), "platform_connectors", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_platform_connectors_provider"), "platform_connectors", "provider = 'github'"
    )
    op.drop_constraint(
        op.f("ck_connected_repositories_provider"),
        "connected_repositories",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_connected_repositories_provider"), "connected_repositories", "provider = 'github'"
    )
    op.create_unique_constraint(
        "uq_project_connector_account",
        "platform_connectors",
        ["project_id", "provider", "external_account_id"],
    )

    op.execute("DELETE FROM outbox_messages WHERE topic LIKE 'devops_platform.applications.%'")
    op.drop_index("ix_application_deployments_history", table_name="application_deployments")
    op.drop_table("application_deployments")
    op.drop_index("ix_application_delivery_due", table_name="application_delivery_steps")
    op.drop_table("application_delivery_steps")
    op.drop_table("application_delivery_idempotency")
    op.drop_index("ix_applications_project_updated", table_name="applications")
    op.drop_index("ix_applications_preview", table_name="applications")
    op.drop_table("applications")
    op.drop_table("application_webhook_events")

    # Fold the former registration table into the Project aggregate's identity row.
    op.add_column("projects", sa.Column("owning_team_id", sa.Uuid(), nullable=True))
    op.add_column("projects", sa.Column("owning_team_name", sa.String(length=100), nullable=True))
    op.add_column(
        "projects",
        sa.Column("configured", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_foreign_key(
        "fk_projects_owning_team_id_teams", "projects", "teams", ["owning_team_id"], ["id"]
    )
    op.execute(
        "UPDATE projects AS p SET owning_team_id = r.owning_team_id, "
        "owning_team_name = r.owning_team_name, configured = r.configured "
        "FROM project_registrations AS r WHERE p.id = r.project_id"
    )
    op.drop_constraint(
        "fk_project_environments_project_id_project_registrations",
        "project_environments",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_project_environments_project_id_projects",
        "project_environments",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_table("project_registrations")


def downgrade() -> None:
    raise RuntimeError("The removed internal application delivery data cannot be restored.")
