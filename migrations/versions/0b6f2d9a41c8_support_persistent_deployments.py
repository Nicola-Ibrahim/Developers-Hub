"""Support customer workflow deployments for persistent environments."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0b6f2d9a41c8"
down_revision: str | Sequence[str] | None = "f38c1a7d9e20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("fk_deployment_environment", "deployments", type_="foreignkey")
    op.drop_constraint("ck_deployments_worker_claim", "deployments", type_="check")
    op.alter_column("deployments", "environment_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column(
        "deployments",
        sa.Column("project_environment_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "deployments",
        sa.Column(
            "execution_strategy",
            sa.String(length=32),
            nullable=False,
            server_default="hub_managed",
        ),
    )
    op.add_column(
        "deployments",
        sa.Column("external_workflow_run_id", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "deployments",
        sa.Column("next_observation_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_deployment_environment",
        "deployments",
        "environment_instances",
        ["project_id", "environment_id"],
        ["project_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_deployment_project_environment",
        "deployments",
        "project_environments",
        ["project_id", "project_environment_id"],
        ["project_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_deployment_project_environment",
        "deployments",
        ["project_id", "project_environment_id", "id"],
    )
    op.create_check_constraint(
        "worker_claim",
        "deployments",
        "(execution_strategy = 'customer_github_actions' AND claim_token IS NULL "
        "AND claim_expires_at IS NULL) OR (execution_strategy = 'hub_managed' AND "
        "((status <> 'deploying' AND claim_token IS NULL AND claim_expires_at IS NULL) OR "
        "(claim_token IS NOT NULL AND claim_expires_at IS NOT NULL AND "
        "status IN ('deploying','verifying','deleting'))))",
    )
    op.create_check_constraint(
        "execution_strategy",
        "deployments",
        "execution_strategy IN ('hub_managed','customer_github_actions')",
    )
    op.create_check_constraint(
        "execution_strategy_state",
        "deployments",
        "(execution_strategy = 'hub_managed' AND project_environment_id IS NULL "
        "AND external_workflow_run_id IS NULL AND next_observation_at IS NULL) OR "
        "(execution_strategy = 'customer_github_actions' AND environment_id IS NULL "
        "AND project_environment_id IS NOT NULL AND "
        "(external_workflow_run_id IS NULL OR external_workflow_run_id ~ '^[0-9]{1,20}$'))",
    )
    op.create_check_constraint(
        "environment_reference",
        "deployments",
        "(environment_id IS NOT NULL AND project_environment_id IS NULL) OR "
        "(environment_id IS NULL AND project_environment_id IS NOT NULL)",
    )
    op.create_check_constraint(
        "external_observation_schedule",
        "deployments",
        "next_observation_at IS NULL OR "
        "(execution_strategy = 'customer_github_actions' "
        "AND status IN ('deploying','verifying') AND started_at IS NOT NULL "
        "AND next_observation_at >= started_at)",
    )
    op.alter_column("deployments", "execution_strategy", server_default=None)


def downgrade() -> None:
    op.drop_constraint("ck_deployments_external_observation_schedule", "deployments", type_="check")
    op.drop_constraint("ck_deployments_environment_reference", "deployments", type_="check")
    op.drop_constraint("ck_deployments_execution_strategy_state", "deployments", type_="check")
    op.drop_constraint("ck_deployments_execution_strategy", "deployments", type_="check")
    op.drop_constraint("ck_deployments_worker_claim", "deployments", type_="check")
    op.drop_constraint("uq_deployment_project_environment", "deployments", type_="unique")
    op.drop_constraint("fk_deployment_project_environment", "deployments", type_="foreignkey")
    op.drop_constraint("fk_deployment_environment", "deployments", type_="foreignkey")
    op.drop_column("deployments", "next_observation_at")
    op.drop_column("deployments", "external_workflow_run_id")
    op.drop_column("deployments", "execution_strategy")
    op.drop_column("deployments", "project_environment_id")
    op.alter_column("deployments", "environment_id", existing_type=sa.Uuid(), nullable=False)
    op.create_foreign_key(
        "fk_deployment_environment",
        "deployments",
        "environment_instances",
        ["project_id", "environment_id"],
        ["project_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "worker_claim",
        "deployments",
        "(status <> 'deploying' AND claim_token IS NULL AND claim_expires_at IS NULL) OR "
        "(claim_token IS NOT NULL AND claim_expires_at IS NOT NULL AND "
        "status IN ('deploying','verifying','deleting'))",
    )
