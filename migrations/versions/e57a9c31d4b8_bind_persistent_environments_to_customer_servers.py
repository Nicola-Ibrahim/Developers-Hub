"""Bind persistent project environments to organization-owned VPS destinations."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e57a9c31d4b8"
down_revision: str | Sequence[str] | None = "d3e4f5a6b7c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("project_environments", sa.Column("organization_id", sa.Uuid()))
    op.add_column("project_environments", sa.Column("customer_server_id", sa.Uuid()))
    op.add_column("project_environments", sa.Column("domain", sa.String(length=253)))
    op.execute(
        "UPDATE project_environments AS environment "
        "SET organization_id = project.organization_id "
        "FROM projects AS project WHERE project.id = environment.project_id"
    )
    op.execute(
        "UPDATE project_environments AS environment "
        "SET customer_server_id = onboarding.development_server_id, "
        "domain = onboarding.parameters ->> 'development_domain' "
        "FROM project_onboardings AS onboarding "
        "WHERE onboarding.project_id = environment.project_id "
        "AND onboarding.development_environment_id = environment.id "
        "AND onboarding.stage <> 'draft'"
    )
    op.execute(
        "UPDATE project_environments AS environment "
        "SET customer_server_id = onboarding.production_server_id, "
        "domain = onboarding.parameters ->> 'production_domain' "
        "FROM project_onboardings AS onboarding "
        "WHERE onboarding.project_id = environment.project_id "
        "AND onboarding.production_environment_id = environment.id "
        "AND onboarding.stage <> 'draft'"
    )
    op.alter_column("project_environments", "organization_id", nullable=False)
    op.create_unique_constraint(
        "uq_project_environment_org_id",
        "project_environments",
        ["organization_id", "id"],
    )
    op.create_check_constraint(
        "hosting_assignment",
        "project_environments",
        "(customer_server_id IS NULL AND domain IS NULL) OR "
        "(customer_server_id IS NOT NULL AND domain IS NOT NULL AND lifetime = 'persistent')",
    )
    op.create_foreign_key(
        "fk_project_environment_organization",
        "project_environments",
        "projects",
        ["organization_id", "project_id"],
        ["organization_id", "id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_project_environment_customer_server_organization",
        "project_environments",
        "customer_vps",
        ["organization_id", "customer_server_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_project_environment_customer_server_organization",
        "project_environments",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_project_environment_organization",
        "project_environments",
        type_="foreignkey",
    )
    op.drop_constraint(
        "ck_project_environments_hosting_assignment", "project_environments", type_="check"
    )
    op.drop_constraint("uq_project_environment_org_id", "project_environments", type_="unique")
    op.drop_column("project_environments", "domain")
    op.drop_column("project_environments", "customer_server_id")
    op.drop_column("project_environments", "organization_id")
