"""Prevent stale deployments from replacing a newer active release."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "47b2c8a9d013"
down_revision: str | Sequence[str] | None = "1c4d7e9a2b60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "active_service_releases",
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        UPDATE active_service_releases AS active
        SET accepted_at = deployment.created_at
        FROM deployments AS deployment
        WHERE deployment.project_id = active.project_id
          AND deployment.project_environment_id = active.environment_id
          AND deployment.id = active.deployment_id
        """
    )
    op.alter_column("active_service_releases", "accepted_at", nullable=False)


def downgrade() -> None:
    op.drop_column("active_service_releases", "accepted_at")
