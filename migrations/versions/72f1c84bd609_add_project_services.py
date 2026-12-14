"""Persist deployable services with project-scoped repository ownership."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "72f1c84bd609"
down_revision: str | Sequence[str] | None = "3ad7f41c9e20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "services",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("service_name", sa.String(length=63), nullable=False),
        sa.Column("configuration_revision", sa.Integer(), nullable=False),
        sa.Column("specification", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "configuration_revision >= 1", name="ck_services_configuration_revision"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_services_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "repository_id"],
            ["connected_repositories.project_id", "connected_repositories.id"],
            name="fk_service_source_repository_project",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_services"),
        sa.UniqueConstraint("project_id", "id", name="uq_service_project_id"),
        sa.UniqueConstraint(
            "project_id",
            "id",
            "repository_id",
            name="uq_service_project_repository_identity",
        ),
        sa.UniqueConstraint("project_id", "service_name", name="uq_service_project_name"),
    )
    op.create_index(
        "ix_services_project_updated", "services", ["project_id", "updated_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_services_project_updated", table_name="services")
    op.drop_table("services")
