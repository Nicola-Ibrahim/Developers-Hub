"""add project provider connections and repository-level access

Revision ID: 8d72ac019e40
Revises: 47e65e985b56
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8d72ac019e40"
down_revision: str | Sequence[str] | None = "47e65e985b56"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_connectors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("external_account_id", sa.String(length=255), nullable=False),
        sa.Column("credential_reference", sa.String(length=500), nullable=False),
        sa.Column("connected_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "provider IN ('github', 'gitlab')", name=op.f("ck_platform_connectors_provider")
        ),
        sa.ForeignKeyConstraint(
            ["connected_by"], ["users.id"], name=op.f("fk_platform_connectors_connected_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="CASCADE",
            name=op.f("fk_platform_connectors_project_id_projects"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_connectors")),
    )
    op.create_table(
        "connected_repositories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("connector_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_repository_id", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=200), nullable=False),
        sa.Column("web_url", sa.String(length=500), nullable=False),
        sa.Column("default_branch", sa.String(length=255), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "provider IN ('github', 'gitlab')", name=op.f("ck_connected_repositories_provider")
        ),
        sa.ForeignKeyConstraint(
            ["connector_id"],
            ["platform_connectors.id"],
            ondelete="CASCADE",
            name=op.f("fk_connected_repositories_connector_id_platform_connectors"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="CASCADE",
            name=op.f("fk_connected_repositories_project_id_projects"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connected_repositories")),
        sa.UniqueConstraint(
            "project_id",
            "provider",
            "provider_repository_id",
            name="uq_project_provider_repository",
        ),
    )
    op.create_table(
        "repository_accesses",
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.CheckConstraint(
            "role IN ('editor', 'viewer')", name=op.f("ck_repository_accesses_role")
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["connected_repositories.id"],
            ondelete="CASCADE",
            name=op.f("fk_repository_accesses_repository_id_connected_repositories"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
            name=op.f("fk_repository_accesses_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("repository_id", "user_id", name=op.f("pk_repository_accesses")),
    )


def downgrade() -> None:
    op.drop_table("repository_accesses")
    op.drop_table("connected_repositories")
    op.drop_table("platform_connectors")
