"""Persist customer project onboarding and accepted hosting blueprints."""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6b3f2a9d8c10"
down_revision: str | Sequence[str] | None = "5a1c8b3e7d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_onboardings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("blueprint_id", sa.String(length=100), nullable=True),
        sa.Column("blueprint_version", sa.String(length=32), nullable=True),
        sa.Column("service_id", sa.Uuid(), nullable=True),
        sa.Column("development_environment_id", sa.Uuid(), nullable=True),
        sa.Column("production_environment_id", sa.Uuid(), nullable=True),
        sa.Column("development_server_id", sa.Uuid(), nullable=True),
        sa.Column("production_server_id", sa.Uuid(), nullable=True),
        sa.Column("parameters", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision >= 0", name="ck_project_onboardings_revision_nonnegative"),
        sa.CheckConstraint(
            "(stage = 'draft' AND blueprint_id IS NULL AND blueprint_version IS NULL "
            "AND service_id IS NULL AND development_environment_id IS NULL "
            "AND production_environment_id IS NULL AND development_server_id IS NULL "
            "AND production_server_id IS NULL AND parameters IS NULL AND revision = 0) OR "
            "(stage = 'blueprint_selected' AND blueprint_id IS NOT NULL "
            "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
            "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
            "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
            "AND parameters IS NOT NULL AND revision >= 1)",
            name="ck_project_onboardings_stage_blueprint_state",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_onboarding_project_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "service_id"],
            ["services.project_id", "services.id"],
            name="fk_onboarding_service_project",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "development_environment_id"],
            ["project_environments.project_id", "project_environments.id"],
            name="fk_onboarding_development_environment_project",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "production_environment_id"],
            ["project_environments.project_id", "project_environments.id"],
            name="fk_onboarding_production_environment_project",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "development_server_id"],
            ["customer_vps.organization_id", "customer_vps.id"],
            name="fk_onboarding_development_server_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "production_server_id"],
            ["customer_vps.organization_id", "customer_vps.id"],
            name="fk_onboarding_production_server_organization",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", name="uq_project_onboardings_project_id"),
    )
    bind = op.get_bind()
    onboarding = sa.table(
        "project_onboardings",
        sa.column("id", sa.Uuid()),
        sa.column("project_id", sa.Uuid()),
        sa.column("organization_id", sa.Uuid()),
        sa.column("stage", sa.String()),
        sa.column("revision", sa.Integer()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = sa.func.now()
    projects = sa.table(
        "projects",
        sa.column("id", sa.Uuid()),
        sa.column("organization_id", sa.Uuid()),
    )
    for project_id, organization_id in bind.execute(
        sa.select(projects.c.id, projects.c.organization_id)
    ):
        bind.execute(
            sa.insert(onboarding).values(
                id=uuid4(),
                project_id=project_id,
                organization_id=organization_id,
                stage="draft",
                revision=0,
                created_at=now,
                updated_at=now,
            )
        )


def downgrade() -> None:
    op.drop_table("project_onboardings")
