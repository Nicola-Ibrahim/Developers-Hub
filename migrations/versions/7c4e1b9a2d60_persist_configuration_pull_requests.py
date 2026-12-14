"""Persist customer configuration pull request progress."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c4e1b9a2d60"
down_revision: str | Sequence[str] | None = "6b3f2a9d8c10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_onboardings",
        sa.Column("configuration_pull_request_number", sa.Integer(), nullable=True),
    )
    op.add_column(
        "project_onboardings",
        sa.Column("configuration_branch", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "project_onboardings",
        sa.Column("configuration_pull_request_url", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "project_onboardings",
        sa.Column("configuration_head_commit_sha", sa.String(length=64), nullable=True),
    )
    op.drop_constraint(
        "ck_project_onboardings_stage_blueprint_state", "project_onboardings", type_="check"
    )
    op.create_check_constraint(
        "ck_project_onboardings_stage_blueprint_state",
        "project_onboardings",
        "(stage = 'draft' AND blueprint_id IS NULL AND blueprint_version IS NULL "
        "AND service_id IS NULL AND development_environment_id IS NULL "
        "AND production_environment_id IS NULL AND development_server_id IS NULL "
        "AND production_server_id IS NULL AND parameters IS NULL AND revision = 0 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL) OR "
        "(stage = 'blueprint_selected' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 1 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL) OR "
        "(stage = 'configuration_proposed' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 2 "
        "AND configuration_pull_request_number > 0 AND configuration_branch IS NOT NULL "
        "AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_project_onboardings_stage_blueprint_state", "project_onboardings", type_="check"
    )
    op.create_check_constraint(
        "ck_project_onboardings_stage_blueprint_state",
        "project_onboardings",
        "(stage = 'draft' AND blueprint_id IS NULL AND blueprint_version IS NULL "
        "AND service_id IS NULL AND development_environment_id IS NULL "
        "AND production_environment_id IS NULL AND development_server_id IS NULL "
        "AND production_server_id IS NULL AND parameters IS NULL AND revision = 0) OR "
        "(stage = 'blueprint_selected' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 1)",
    )
    op.drop_column("project_onboardings", "configuration_head_commit_sha")
    op.drop_column("project_onboardings", "configuration_pull_request_url")
    op.drop_column("project_onboardings", "configuration_branch")
    op.drop_column("project_onboardings", "configuration_pull_request_number")
