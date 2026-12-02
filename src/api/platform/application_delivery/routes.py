"""Application template, creation, deployment and webhook routes."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Header, Request

from api.core.dependencies import platform_access
from api.core.errors import error_responses, raise_application_error
from api.platform.application_delivery.schemas import (
    ApplicationAccepted,
    ApplicationCreate,
    ApplicationDetail,
    ApplicationView,
    DeliveryStepView,
    DeploymentRequest,
    DeploymentView,
    LocalPreviewCreate,
    ResourceAttachment,
    TemplateView,
    WebhookResponse,
)
from devops_platform.application.applications.create_application.command import (
    ApplicationRegistration,
    CreateApplication,
)
from devops_platform.application.applications.get_application.query import (
    ReadApplication,
)
from devops_platform.application.applications.list_applications.query import (
    ReadApplications,
)
from devops_platform.application.applications.read_templates.query import ReadTemplates
from devops_platform.application.interfaces.module import DeveloperPlatformModule
from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.software_delivery.attach_database.command import (
    AttachDatabase,
    ResourceAttachmentSpec,
)
from devops_platform.application.software_delivery.create_local_preview.command import (
    CreateLocalPreview,
    LocalPreviewRegistration,
)
from devops_platform.application.software_delivery.deploy_application.command import (
    DeployApplication,
    DeploymentSpec,
)
from devops_platform.application.software_delivery.handle_preview_webhook.command import (
    ProcessGithubPreviewWebhook,
)
from devops_platform.application.software_delivery.read_deployment_history.query import (
    ReadDeploymentHistory,
)
from devops_platform.application.software_delivery.retry_delivery_step.command import (
    RetryDeliveryStep,
)
from devops_platform.application.software_delivery.shared.models import (
    ApplicationDetails,
    DeliveryStepDetails,
    DeploymentDetails,
)

router = APIRouter()
PlatformAccess = Annotated[AccessContext, Depends(platform_access)]
IdempotencyKey = Annotated[str, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def _application(row: ApplicationDetails) -> ApplicationView:
    return ApplicationView.model_validate(row.__dict__)


def _step(row: DeliveryStepDetails) -> DeliveryStepView:
    return DeliveryStepView.model_validate(row.__dict__)


def _deployment(row: DeploymentDetails) -> DeploymentView:
    return DeploymentView.model_validate(row.__dict__)


@router.get(
    "/templates",
    response_model=list[TemplateView],
    tags=["templates"],
)
@inject
async def templates(module: FromDishka[DeveloperPlatformModule]) -> list[TemplateView]:
    message = ReadTemplates()
    result = await module.query(message)
    return [
        TemplateView(
            id=item.template_id,
            version=item.version,
            language=item.language,
            name=item.display_name,
            description=item.description,
        )
        for item in result.on_match(lambda items: items, raise_application_error)
    ]


@router.post(
    "/applications",
    response_model=ApplicationAccepted,
    status_code=202,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["applications"],
)
@inject
async def create_application(
    body: ApplicationCreate,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
) -> ApplicationAccepted:
    message = CreateApplication(
        access=access,
        request=ApplicationRegistration(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    return result.on_match(
        lambda value: ApplicationAccepted(application=_application(value[0]), replayed=value[1]),
        raise_application_error,
    )


@router.post(
    "/applications/local-preview",
    response_model=ApplicationAccepted,
    status_code=202,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["applications"],
)
@inject
async def create_local_preview(
    body: LocalPreviewCreate,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
) -> ApplicationAccepted:
    message = CreateLocalPreview(
        access=access,
        request=LocalPreviewRegistration(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    return result.on_match(
        lambda value: ApplicationAccepted(application=_application(value[0]), replayed=value[1]),
        raise_application_error,
    )


@router.get(
    "/applications",
    response_model=list[ApplicationView],
    responses=error_responses(400, 401, 403, 409, 503),
    tags=["applications"],
)
@inject
async def applications(
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
) -> list[ApplicationView]:
    message = ReadApplications(access=access)
    result = await module.query(message)
    return [
        _application(item) for item in result.on_match(lambda items: items, raise_application_error)
    ]


@router.get(
    "/applications/{application_id}",
    response_model=ApplicationDetail,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["applications"],
)
@inject
async def application(
    application_id: UUID,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
) -> ApplicationDetail:
    message = ReadApplication(access=access, application_id=application_id)
    result = await module.query(message)
    return result.on_match(
        lambda value: ApplicationDetail(
            application=_application(value[0]), steps=[_step(item) for item in value[1]]
        ),
        raise_application_error,
    )


@router.post(
    "/applications/{application_id}/resources",
    response_model=DeliveryStepView,
    status_code=202,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["applications"],
)
@inject
async def attach_resource(
    application_id: UUID,
    body: ResourceAttachment,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
) -> DeliveryStepView:
    message = AttachDatabase(
        access=access,
        application_id=application_id,
        request=ResourceAttachmentSpec(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    return result.on_match(lambda value: _step(value), raise_application_error)


@router.post(
    "/applications/{application_id}/deployments",
    response_model=DeploymentView,
    status_code=202,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["deployments"],
)
@inject
async def deploy(
    application_id: UUID,
    body: DeploymentRequest,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
) -> DeploymentView:
    message = DeployApplication(
        access=access,
        application_id=application_id,
        request=DeploymentSpec(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    return result.on_match(lambda value: _deployment(value), raise_application_error)


@router.get(
    "/applications/{application_id}/deployments",
    response_model=list[DeploymentView],
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["deployments"],
)
@inject
async def deployment_history(
    application_id: UUID,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
) -> list[DeploymentView]:
    message = ReadDeploymentHistory(access=access, application_id=application_id)
    result = await module.query(message)
    return [
        _deployment(item) for item in result.on_match(lambda items: items, raise_application_error)
    ]


@router.post(
    "/applications/{application_id}/steps/{step_id}/retry",
    response_model=DeliveryStepView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["applications"],
)
@inject
async def retry_step(
    application_id: UUID,
    step_id: UUID,
    access: PlatformAccess,
    module: FromDishka[DeveloperPlatformModule],
) -> DeliveryStepView:
    message = RetryDeliveryStep(
        access=access, application_id=application_id, step_id=step_id, now=datetime.now(UTC)
    )
    result = await module.execute(message)
    return result.on_match(lambda value: _step(value), raise_application_error)


@router.post(
    "/webhooks/github",
    response_model=WebhookResponse,
    responses=error_responses(400, 401, 403, 409, 503),
    tags=["integrations"],
)
@inject
async def github_webhook(
    request: Request,
    module: FromDishka[DeveloperPlatformModule],
) -> WebhookResponse:
    message = ProcessGithubPreviewWebhook(
        raw_body=await request.body(),
        signature=request.headers.get("x-hub-signature-256"),
        delivery_id=request.headers.get("x-github-delivery"),
        event=request.headers.get("x-github-event"),
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    return result.on_match(
        lambda value: WebhookResponse(
            accepted=value.accepted,
            duplicate=value.duplicate,
            application_id=value.application_id,
            cleanup_count=value.cleanup_count,
            reason=value.reason,
        ),
        raise_application_error,
    )
