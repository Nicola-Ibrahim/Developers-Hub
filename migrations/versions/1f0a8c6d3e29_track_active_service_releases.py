"""Track the latest healthy deployment for each service environment."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1f0a8c6d3e29"
down_revision: str | Sequence[str] | None = "0b6f2d9a41c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "active_service_releases",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("deployment_id", sa.Uuid(), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "service_id"],
            ["services.project_id", "services.id"],
            name="fk_active_release_service",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "environment_id"],
            ["project_environments.project_id", "project_environments.id"],
            name="fk_active_release_environment",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "environment_id", "deployment_id"],
            [
                "deployments.project_id",
                "deployments.project_environment_id",
                "deployments.id",
            ],
            name="fk_active_release_deployment",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "project_id", "service_id", "environment_id", name="pk_active_service_releases"
        ),
    )
    op.execute(
        """
        INSERT INTO active_service_releases
            (project_id, service_id, environment_id, deployment_id, activated_at)
        SELECT DISTINCT ON (d.project_id, b.service_id, d.project_environment_id)
            d.project_id, b.service_id, d.project_environment_id, d.id, d.ready_at
        FROM deployments AS d
        JOIN builds AS b
          ON b.project_id = d.project_id
         AND b.repository_id = d.repository_id
         AND b.id = d.build_id
        WHERE d.execution_strategy = 'customer_github_actions'
          AND d.status = 'ready'
          AND d.project_environment_id IS NOT NULL
          AND b.service_id IS NOT NULL
          AND d.ready_at IS NOT NULL
        ORDER BY d.project_id, b.service_id, d.project_environment_id,
                 d.ready_at DESC, d.id DESC
        """
    )


def downgrade() -> None:
    op.drop_table("active_service_releases")
