"""Map durable onboarding rows to and from the domain aggregate."""

from hub.application.shared.errors import ledger_unavailable
from hub.domain.infrastructure.blueprint import FASTAPI_VPS_POSTGRESQL, HostingBlueprintParameters
from hub.domain.onboarding.project_onboarding import ProjectOnboarding, ProjectOnboardingStage
from hub.infra.persistence.models.onboarding import ProjectOnboardingRow


def onboarding_values(onboarding: ProjectOnboarding) -> dict[str, object]:
    blueprint = onboarding.blueprint
    parameters = onboarding.parameters
    return {
        "id": onboarding.id,
        "project_id": onboarding.project_id,
        "organization_id": onboarding.organization_id,
        "stage": onboarding.stage.value,
        "revision": onboarding.revision,
        "blueprint_id": None if blueprint is None else blueprint.id,
        "blueprint_version": None if blueprint is None else blueprint.version,
        "service_id": None if parameters is None else parameters.service_id,
        "development_environment_id": (
            None if parameters is None else parameters.development_environment_id
        ),
        "production_environment_id": (
            None if parameters is None else parameters.production_environment_id
        ),
        "development_server_id": None if parameters is None else parameters.development_server_id,
        "production_server_id": None if parameters is None else parameters.production_server_id,
        "parameters": (
            None
            if parameters is None
            else {
                "development_domain": parameters.development_domain,
                "production_domain": parameters.production_domain,
                "development_host_key_fingerprint": parameters.development_host_key_fingerprint,
                "production_host_key_fingerprint": parameters.production_host_key_fingerprint,
            }
        ),
        "configuration_pull_request_number": onboarding.configuration_pull_request_number,
        "configuration_branch": onboarding.configuration_branch,
        "configuration_pull_request_url": onboarding.configuration_pull_request_url,
        "configuration_head_commit_sha": onboarding.configuration_head_commit_sha,
        "completed_at": onboarding.completed_at,
        "completion_deployment_id": onboarding.completion_deployment_id,
    }


def onboarding_from_row(row: ProjectOnboardingRow) -> ProjectOnboarding:
    if row.stage == ProjectOnboardingStage.DRAFT.value:
        return ProjectOnboarding.start(
            onboarding_id=row.id,
            project_id=row.project_id,
            organization_id=row.organization_id,
        )
    if (
        row.blueprint_id != FASTAPI_VPS_POSTGRESQL.id
        or row.blueprint_version != FASTAPI_VPS_POSTGRESQL.version
        or row.parameters is None
        or row.service_id is None
        or row.development_environment_id is None
        or row.production_environment_id is None
        or row.development_server_id is None
        or row.production_server_id is None
    ):
        raise ledger_unavailable()
    data = row.parameters
    parameters = HostingBlueprintParameters(
        service_id=row.service_id,
        development_environment_id=row.development_environment_id,
        production_environment_id=row.production_environment_id,
        development_server_id=row.development_server_id,
        production_server_id=row.production_server_id,
        development_domain=data["development_domain"],
        production_domain=data["production_domain"],
        development_host_key_fingerprint=data["development_host_key_fingerprint"],
        production_host_key_fingerprint=data["production_host_key_fingerprint"],
    )
    return ProjectOnboarding(
        id=row.id,
        project_id=row.project_id,
        organization_id=row.organization_id,
        stage=ProjectOnboardingStage(row.stage),
        revision=row.revision,
        blueprint=FASTAPI_VPS_POSTGRESQL,
        parameters=parameters,
        configuration_pull_request_number=row.configuration_pull_request_number,
        configuration_branch=row.configuration_branch,
        configuration_pull_request_url=row.configuration_pull_request_url,
        configuration_head_commit_sha=row.configuration_head_commit_sha,
        completed_at=row.completed_at,
        completion_deployment_id=row.completion_deployment_id,
    )
