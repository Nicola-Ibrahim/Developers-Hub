"""Track customer GitHub Actions execution on the existing Build aggregate."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: str | Sequence[str] | None = "b17e3c9a6d42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "builds",
        sa.Column(
            "execution_strategy",
            sa.String(length=32),
            server_default="hub_managed",
            nullable=False,
        ),
    )
    op.add_column("builds", sa.Column("external_workflow_run_id", sa.String(length=20)))
    op.create_check_constraint(
        "execution_strategy",
        "builds",
        "execution_strategy IN ('hub_managed','customer_github_actions')",
    )
    op.create_check_constraint(
        "execution_strategy_target",
        "builds",
        "(execution_strategy = 'hub_managed' AND target_id <> 'github-actions') OR "
        "(execution_strategy = 'customer_github_actions' AND target_id = 'github-actions')",
    )
    op.create_check_constraint(
        "external_workflow_run_id",
        "builds",
        "external_workflow_run_id IS NULL OR external_workflow_run_id ~ '^[0-9]{1,20}$'",
    )
    op.create_check_constraint(
        "external_run_strategy_state",
        "builds",
        "(execution_strategy = 'hub_managed' AND external_workflow_run_id IS NULL) OR "
        "(execution_strategy = 'customer_github_actions' AND "
        "(status != 'succeeded' OR external_workflow_run_id IS NOT NULL))",
    )
    op.drop_constraint("ck_builds_worker_claim_state", "builds", type_="check")
    op.create_check_constraint(
        "worker_claim_state",
        "builds",
        "(status = 'running' AND execution_strategy = 'hub_managed' "
        "AND claim_token IS NOT NULL AND claim_expires_at IS NOT NULL) OR "
        "(status = 'running' AND execution_strategy = 'customer_github_actions' "
        "AND claim_token IS NULL AND claim_expires_at IS NULL) OR "
        "(status != 'running' AND claim_token IS NULL AND claim_expires_at IS NULL)",
    )
    op.create_unique_constraint(
        "uq_builds_repository_external_run", "builds", ["repository_id", "external_workflow_run_id"]
    )
    op.create_index(
        "ix_builds_external_recovery",
        "builds",
        ["execution_strategy", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_builds_external_recovery", table_name="builds")
    op.drop_constraint("uq_builds_repository_external_run", "builds", type_="unique")
    op.drop_constraint("ck_builds_worker_claim_state", "builds", type_="check")
    op.create_check_constraint(
        "worker_claim_state",
        "builds",
        "(status = 'running' AND claim_token IS NOT NULL AND claim_expires_at IS NOT NULL) "
        "OR (status != 'running' AND claim_token IS NULL AND claim_expires_at IS NULL)",
    )
    op.drop_constraint("ck_builds_external_workflow_run_id", "builds", type_="check")
    op.drop_constraint("ck_builds_external_run_strategy_state", "builds", type_="check")
    op.drop_constraint("ck_builds_execution_strategy_target", "builds", type_="check")
    op.drop_constraint("ck_builds_execution_strategy", "builds", type_="check")
    op.drop_column("builds", "external_workflow_run_id")
    op.drop_column("builds", "execution_strategy")
