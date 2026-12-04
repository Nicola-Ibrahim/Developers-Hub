"""Application template, creation, deployment and webhook routes."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, HTTPException, Request, Response

from api.core.dependencies import ProjectAccess, TargetAccess
from api.core.errors import error_responses, raise_application_error
from api.core.pagination import (
    DEFAULT_PAGE_SIZE,
    PageLimit,
    decode_cursor,
    encode_cursor,
    parse_cursor_timestamp,
)
from api.platform.application_delivery.schemas import (
    ApplicationCreate,
    ApplicationDetail,
    ApplicationPage,
    ApplicationView,
    DeliveryStepView,
    DeploymentPage,
    DeploymentRequest,
    DeploymentView,
    LocalPreviewCreate,
    ResourceAttachment,
    TemplateView,
    WebhookResponse,
)
from api.platform.resources.schemas import AcceptedWork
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
    DeploymentStatus,
    WorkloadStatus,
)

router = APIRouter()
_MAX_GITHUB_WEBHOOK_BYTES = 1_048_576
IdempotencyKey = Annotated[str, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def _application(row: ApplicationDetails) -> ApplicationView:
    return ApplicationView.model_validate(row, from_attributes=True)


def _step(row: DeliveryStepDetails) -> DeliveryStepView:
    return DeliveryStepView.model_validate(row, from_attributes=True)


def _deployment(row: DeploymentDetails) -> DeploymentView:
    return DeploymentView.model_validate(row, from_attributes=True)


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
    "/projects/{project_id}/applications",
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["applications"],
)
@inject
async def create_application(
    body: ApplicationCreate,
    request: Request,
    response: Response,
    access: ProjectAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
) -> AcceptedWork:
    message = CreateApplication(
        access=access,
        request=ApplicationRegistration(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    accepted = result.on_match(
        lambda value: AcceptedWork(
            work_id=value[0].id,
            work_type="application",
            application_id=value[0].id,
            status=value[0].status,
            replayed=value[1],
            status_url=str(request.app.url_path_for("application", application_id=value[0].id)),
        ),
        raise_application_error,
    )
    response.headers["Location"] = accepted.status_url
    return accepted


@router.post(
    "/projects/{project_id}/applications/local-preview",
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["applications"],
)
@inject
async def create_local_preview(
    body: LocalPreviewCreate,
    request: Request,
    response: Response,
    access: ProjectAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
) -> AcceptedWork:
    message = CreateLocalPreview(
        access=access,
        request=LocalPreviewRegistration(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    accepted = result.on_match(
        lambda value: AcceptedWork(
            work_id=value[0].id,
            work_type="application",
            application_id=value[0].id,
            status=value[0].status,
            replayed=value[1],
            status_url=str(request.app.url_path_for("application", application_id=value[0].id)),
        ),
        raise_application_error,
    )
    response.headers["Location"] = accepted.status_url
    return accepted


@router.get(
    "/projects/{project_id}/applications",
    response_model=ApplicationPage,
    responses=error_responses(400, 401, 403, 409, 422, 503),
    tags=["applications"],
)
@inject
async def applications(
    access: ProjectAccess,
    module: FromDishka[DeveloperPlatformModule],
    cursor: str | None = None,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    status: WorkloadStatus | None = None,
    environment_id: UUID | None = None,
) -> ApplicationPage:
    message = ReadApplications(
        access=access,
        limit=limit,
        after=decode_cursor(cursor, parse_cursor_timestamp, UUID),
        status=status,
        environment_id=environment_id,
    )
    result = await module.query(message)
    rows = result.on_match(lambda items: items, raise_application_error)
    return ApplicationPage(
        items=[_application(item) for item in rows[:limit]],
        next_cursor=encode_cursor(rows[limit - 1].updated_at.isoformat(), str(rows[limit - 1].id))
        if len(rows) > limit
        else None,
    )


@router.get(
    "/applications/{application_id}",
    response_model=ApplicationDetail,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["applications"],
)
@inject
async def application(
    application_id: UUID,
    access: TargetAccess,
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
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["applications"],
)
@inject
async def attach_resource(
    application_id: UUID,
    body: ResourceAttachment,
    access: TargetAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
    request: Request,
    response: Response,
) -> AcceptedWork:
    message = AttachDatabase(
        access=access,
        application_id=application_id,
        request=ResourceAttachmentSpec(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    step = result.on_match(lambda value: _step(value), raise_application_error)
    status_url = str(request.app.url_path_for("application", application_id=application_id))
    response.headers["Location"] = status_url
    return AcceptedWork(
        work_id=step.id,
        work_type="delivery_step",
        application_id=application_id,
        step_id=step.id,
        status=step.status,
        status_url=status_url,
    )


@router.post(
    "/applications/{application_id}/deployments",
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["deployments"],
)
@inject
async def deploy(
    application_id: UUID,
    body: DeploymentRequest,
    access: TargetAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: IdempotencyKey,
    response: Response,
    request: Request,
) -> AcceptedWork:
    message = DeployApplication(
        access=access,
        application_id=application_id,
        request=DeploymentSpec(**body.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)
    deployment = result.on_match(lambda value: _deployment(value), raise_application_error)
    status_url = str(request.app.url_path_for("deployment_history", application_id=application_id))
    response.headers["Location"] = status_url
    return AcceptedWork(
        work_id=deployment.id,
        work_type="deployment",
        application_id=application_id,
        deployment_id=deployment.id,
        status=deployment.status,
        status_url=status_url,
    )


@router.get(
    "/applications/{application_id}/deployments",
    response_model=DeploymentPage,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["deployments"],
)
@inject
async def deployment_history(
    application_id: UUID,
    access: TargetAccess,
    module: FromDishka[DeveloperPlatformModule],
    cursor: str | None = None,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    status: DeploymentStatus | None = None,
) -> DeploymentPage:
    message = ReadDeploymentHistory(
        access=access,
        application_id=application_id,
        limit=limit,
        after=decode_cursor(cursor, parse_cursor_timestamp, UUID),
        status=status,
    )
    result = await module.query(message)
    rows = result.on_match(lambda items: items, raise_application_error)
    return DeploymentPage(
        items=[_deployment(item) for item in rows[:limit]],
        next_cursor=encode_cursor(rows[limit - 1].created_at.isoformat(), str(rows[limit - 1].id))
        if len(rows) > limit
        else None,
    )


@router.post(
    "/applications/{application_id}/steps/{step_id}/retry",
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["applications"],
)
@inject
async def retry_step(
    application_id: UUID,
    step_id: UUID,
    access: TargetAccess,
    module: FromDishka[DeveloperPlatformModule],
    response: Response,
    request: Request,
) -> AcceptedWork:
    message = RetryDeliveryStep(
        access=access, application_id=application_id, step_id=step_id, now=datetime.now(UTC)
    )
    result = await module.execute(message)
    step = result.on_match(lambda value: _step(value), raise_application_error)
    response.headers["Location"] = str(
        request.app.url_path_for("application", application_id=application_id)
    )
    return AcceptedWork(
        work_id=step.id,
        work_type="delivery_step",
        application_id=application_id,
        step_id=step.id,
        status=step.status,
        status_url=response.headers["Location"],
    )


@router.post(
    "/webhooks/github",
    response_model=WebhookResponse,
    responses=error_responses(400, 401, 403, 409, 413, 503),
    tags=["integrations"],
)
@inject
async def github_webhook(
    request: Request,
    module: FromDishka[DeveloperPlatformModule],
) -> WebhookResponse:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > _MAX_GITHUB_WEBHOOK_BYTES:
                raise HTTPException(status_code=413, detail="Webhook payload is too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid content length") from None

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _MAX_GITHUB_WEBHOOK_BYTES:
            raise HTTPException(status_code=413, detail="Webhook payload is too large")
        body.extend(chunk)

    message = ProcessGithubPreviewWebhook(
        raw_body=bytes(body),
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
