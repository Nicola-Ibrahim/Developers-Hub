"""Persist resumable customer delivery disconnection state."""

from collections.abc import Sequence

from alembic import op

revision: str = "2c9e8a4d1f70"
down_revision: str | Sequence[str] | None = "1f0a8c6d3e29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_project_onboardings_stage_blueprint_state",
        "project_onboardings",
        type_="check",
    )
    op.create_check_constraint(
        "stage_blueprint_state",
        "project_onboardings",
        "(stage = 'draft' AND blueprint_id IS NULL AND blueprint_version IS NULL "
        "AND service_id IS NULL AND development_environment_id IS NULL "
        "AND production_environment_id IS NULL AND development_server_id IS NULL "
        "AND production_server_id IS NULL AND parameters IS NULL AND revision = 0 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL) OR "
        "(stage = 'blueprint_selected' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL "
        "AND service_id IS NOT NULL AND development_environment_id IS NOT NULL "
        "AND production_environment_id IS NOT NULL AND development_server_id IS NOT NULL "
        "AND production_server_id IS NOT NULL AND parameters IS NOT NULL AND revision >= 1 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL) OR "
        "(stage = 'configuration_proposed' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 2 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL) OR "
        "(stage = 'configuration_accepted' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 3 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL) OR "
        "(stage = 'delivery_configuring' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 4 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL) OR "
        "(stage = 'delivery_configured' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 4 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL) OR "
        "(stage = 'delivery_disconnecting' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 5 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_project_onboardings_stage_blueprint_state",
        "project_onboardings",
        type_="check",
    )
    op.create_check_constraint(
        "stage_blueprint_state",
        "project_onboardings",
        "(stage = 'draft' AND blueprint_id IS NULL AND blueprint_version IS NULL "
        "AND service_id IS NULL AND development_environment_id IS NULL "
        "AND production_environment_id IS NULL AND development_server_id IS NULL "
        "AND production_server_id IS NULL AND parameters IS NULL AND revision = 0 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL) OR "
        "(stage = 'blueprint_selected' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL "
        "AND service_id IS NOT NULL AND development_environment_id IS NOT NULL "
        "AND production_environment_id IS NOT NULL AND development_server_id IS NOT NULL "
        "AND production_server_id IS NOT NULL AND parameters IS NOT NULL AND revision >= 1 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL) OR "
        "(stage = 'configuration_proposed' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 2 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL) OR "
        "(stage = 'configuration_accepted' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 3 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL) OR "
        "(stage = 'delivery_configured' AND blueprint_id IS NOT NULL "
        "AND blueprint_version IS NOT NULL AND service_id IS NOT NULL "
        "AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL "
        "AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL "
        "AND parameters IS NOT NULL AND revision >= 4 AND configuration_pull_request_number > 0 "
        "AND configuration_branch IS NOT NULL AND configuration_pull_request_url IS NOT NULL "
        "AND configuration_head_commit_sha IS NOT NULL)",
    )
