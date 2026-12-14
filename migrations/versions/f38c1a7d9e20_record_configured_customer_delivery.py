"""Record successful customer delivery environment configuration."""

from collections.abc import Sequence

from alembic import op

revision: str = "f38c1a7d9e20"
down_revision: str | Sequence[str] | None = "e57a9c31d4b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_SELECTED = """
    blueprint_id IS NOT NULL AND blueprint_version IS NOT NULL AND service_id IS NOT NULL
    AND development_environment_id IS NOT NULL AND production_environment_id IS NOT NULL
    AND development_server_id IS NOT NULL AND production_server_id IS NOT NULL
    AND parameters IS NOT NULL
"""
_PROPOSAL = """
    configuration_pull_request_number > 0 AND configuration_branch IS NOT NULL
    AND configuration_pull_request_url IS NOT NULL AND configuration_head_commit_sha IS NOT NULL
"""


def _stage_state(*, include_delivery_configured: bool) -> str:
    stages = [
        "(stage = 'draft' AND blueprint_id IS NULL AND blueprint_version IS NULL "
        "AND service_id IS NULL AND development_environment_id IS NULL "
        "AND production_environment_id IS NULL AND development_server_id IS NULL "
        "AND production_server_id IS NULL AND parameters IS NULL AND revision = 0 "
        "AND configuration_pull_request_number IS NULL AND configuration_branch IS NULL "
        "AND configuration_pull_request_url IS NULL AND configuration_head_commit_sha IS NULL)",
        "(stage = 'blueprint_selected' AND "
        + _SELECTED
        + " AND revision >= 1 AND configuration_pull_request_number IS NULL "
        "AND configuration_branch IS NULL AND configuration_pull_request_url IS NULL "
        "AND configuration_head_commit_sha IS NULL)",
        "(stage = 'configuration_proposed' AND "
        + _SELECTED
        + " AND revision >= 2 AND "
        + _PROPOSAL
        + ")",
        "(stage = 'configuration_accepted' AND "
        + _SELECTED
        + " AND revision >= 3 AND "
        + _PROPOSAL
        + ")",
    ]
    if include_delivery_configured:
        stages.append(
            "(stage = 'delivery_configured' AND "
            + _SELECTED
            + " AND revision >= 4 AND "
            + _PROPOSAL
            + ")"
        )
    return " OR ".join(f"({stage})" for stage in stages)


def upgrade() -> None:
    op.drop_constraint(
        "ck_project_onboardings_stage_blueprint_state", "project_onboardings", type_="check"
    )
    op.create_check_constraint(
        "stage_blueprint_state",
        "project_onboardings",
        _stage_state(include_delivery_configured=True),
    )


def downgrade() -> None:
    op.execute(
        "UPDATE project_onboardings SET stage = 'configuration_accepted' "
        "WHERE stage = 'delivery_configured'"
    )
    op.drop_constraint(
        "ck_project_onboardings_stage_blueprint_state", "project_onboardings", type_="check"
    )
    op.create_check_constraint(
        "stage_blueprint_state",
        "project_onboardings",
        _stage_state(include_delivery_configured=False),
    )
