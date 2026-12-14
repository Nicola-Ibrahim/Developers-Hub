"""Record verified production completion for customer onboarding."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c48d2a7f1e63"
down_revision: str | Sequence[str] | None = "ab92f16c4d30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_onboardings",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "project_onboardings",
        sa.Column("completion_deployment_id", sa.Uuid(), nullable=True),
    )
    op.create_check_constraint(
        "ck_project_onboardings_completion_state",
        "project_onboardings",
        "(completed_at IS NULL AND completion_deployment_id IS NULL) OR "
        "(completed_at IS NOT NULL AND completion_deployment_id IS NOT NULL "
        "AND revision >= 5 AND stage IN "
        "('configuration_accepted','delivery_configuring','delivery_configured',"
        "'delivery_disconnecting'))",
    )
    op.create_foreign_key(
        "fk_onboarding_completion_production_deployment",
        "project_onboardings",
        "deployments",
        ["project_id", "production_environment_id", "completion_deployment_id"],
        ["project_id", "project_environment_id", "id"],
        ondelete="RESTRICT",
    )
    op.execute(
        sa.text(
            "WITH latest_production_deployment AS ("
            "SELECT DISTINCT ON (deployment.project_id) deployment.project_id, "
            "deployment.project_environment_id, deployment.id, deployment.ready_at "
            "FROM deployments AS deployment JOIN project_onboardings AS onboarding "
            "ON onboarding.project_id = deployment.project_id "
            "AND onboarding.production_environment_id = deployment.project_environment_id "
            "WHERE deployment.execution_strategy = 'customer_github_actions' "
            "AND deployment.status = 'ready' AND deployment.ready_at IS NOT NULL "
            "AND onboarding.stage IN ('configuration_accepted','delivery_configuring',"
            "'delivery_configured','delivery_disconnecting') "
            "AND onboarding.completed_at IS NULL "
            "ORDER BY deployment.project_id, deployment.ready_at DESC, deployment.id DESC) "
            "UPDATE project_onboardings AS onboarding "
            "SET completed_at = deployment.ready_at, "
            "completion_deployment_id = deployment.id, revision = onboarding.revision + 1 "
            "FROM latest_production_deployment AS deployment "
            "WHERE onboarding.project_id = deployment.project_id "
            "AND onboarding.production_environment_id = deployment.project_environment_id "
            "AND onboarding.completed_at IS NULL"
        )
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_onboarding_completion_production_deployment",
        "project_onboardings",
        type_="foreignkey",
    )
    op.drop_constraint(
        "ck_project_onboardings_completion_state",
        "project_onboardings",
        type_="check",
    )
    op.drop_column("project_onboardings", "completion_deployment_id")
    op.drop_column("project_onboardings", "completed_at")
