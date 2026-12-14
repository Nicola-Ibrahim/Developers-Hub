"""Do not bind customer GitHub deployments to an operator target."""

from collections.abc import Sequence

from alembic import op

revision: str = "1c4d7e9a2b60"
down_revision: str | Sequence[str] | None = "c48d2a7f1e63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_deployments_target_status", table_name="deployments")
    op.alter_column("deployments", "target_id", nullable=True)
    op.execute(
        "UPDATE deployments SET target_id = NULL "
        "WHERE execution_strategy = 'customer_github_actions'"
    )
    op.create_index("ix_deployments_target_status", "deployments", ["target_id", "status"])


def downgrade() -> None:
    op.execute(
        "UPDATE deployments SET target_id = 'github-actions' "
        "WHERE execution_strategy = 'customer_github_actions'"
    )
    op.drop_index("ix_deployments_target_status", table_name="deployments")
    op.alter_column("deployments", "target_id", nullable=False)
    op.create_index("ix_deployments_target_status", "deployments", ["target_id", "status"])
