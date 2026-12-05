"""Map delivery persistence rows to application and domain read models."""

from devops_platform.application.software_delivery.shared.models import (
    ApplicationDetails,
    DeliveryStepDetails,
    DeploymentDetails,
)
from devops_platform.domain.entities.application import Application, DeliveryStep
from devops_platform.infra.persistence.models.delivery import (
    ApplicationDeliveryStepRow,
    ApplicationDeploymentRow,
    ApplicationRow,
)


def _application(row: ApplicationRow) -> ApplicationDetails:
    return ApplicationDetails(
        id=row.id,
        project_id=row.project_id,
        environment_id=row.environment_id,
        owner_id=row.owner_id,
        name=row.name,
        template_id=row.template_id,
        template_version=row.template_version,
        repository_url=row.repository_url,
        resource_id=row.resource_id,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        updated_at=row.updated_at,
        is_preview=row.is_preview,
        source_repository=row.source_repository,
        pull_request=row.pull_request,
        expires_at=row.expires_at,
    )


def _step(row: ApplicationDeliveryStepRow) -> DeliveryStepDetails:
    return DeliveryStepDetails(
        id=row.id,
        application_id=row.application_id,
        kind=row.kind,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        attempts=row.attempts,
        error_code=row.error_code,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _deployment(row: ApplicationDeploymentRow) -> DeploymentDetails:
    return DeploymentDetails(
        id=row.id,
        application_id=row.application_id,
        image_digest=row.image_digest,
        target_id=row.target_id,
        status=row.status,  # type: ignore[arg-type]
        url=row.url,
        created_at=row.created_at,
    )


def _domain_application(row: ApplicationRow) -> Application:
    return Application(
        id=row.id,
        project_id=row.project_id,
        environment_id=row.environment_id,
        owner_id=row.owner_id,
        name=row.name,
        template_id=row.template_id,
        template_version=row.template_version,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        updated_at=row.updated_at,
        resource_id=row.resource_id,
    )


def _domain_step(row: ApplicationDeliveryStepRow) -> DeliveryStep:
    return DeliveryStep(
        id=row.id,
        application_id=row.application_id,
        kind=row.kind,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        attempts=row.attempts,
        created_at=row.created_at,
        updated_at=row.updated_at,
        error_code=row.error_code,
    )
