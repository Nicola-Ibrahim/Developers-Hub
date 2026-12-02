"""Database request, inventory and lifecycle routes."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Header, Query, Response

from api.core.dependencies import platform_access
from api.core.errors import error_responses, raise_application_error
from api.platform.resources.schemas import (
    AcceptedOperation,
    ActivityPage,
    ActivityView,
    ConnectionView,
    RenewRequest,
    ResourcePage,
    ResourceRequest,
    ResourceView,
)
from devops_platform.application.interfaces.module import DeveloperPlatformModule
from devops_platform.application.resource_management.delete_database.command import (
    DeleteDatabase,
)
from devops_platform.application.resource_management.get_resource.query import (
    ReadResource,
)
from devops_platform.application.resource_management.list_resources.query import (
    ReadResources,
)
from devops_platform.application.resource_management.read_activity.query import (
    ReadResourceActivity,
)
from devops_platform.application.resource_management.read_connection.query import (
    ReadDatabaseConnection,
)
from devops_platform.application.resource_management.renew_lease.command import (
    RenewDatabase,
)
from devops_platform.application.resource_management.submit_database_request.command import (
    DatabaseRequest,
    RequestTemporaryDatabase,
)
from devops_platform.application.shared.dto import AccessContext

router = APIRouter()
Access = Annotated[AccessContext, Depends(platform_access)]


@router.post(
    "/resources",
    response_model=AcceptedOperation,
    status_code=202,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def request_database(
    command: ResourceRequest,
    response: Response,
    access: Access,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: Annotated[
        str, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    ],
) -> AcceptedOperation:
    message = RequestTemporaryDatabase(
        access=access,
        request=DatabaseRequest(**command.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)

    operation = result.on_match(lambda value: value, raise_application_error)
    response.headers["Location"] = f"/api/v1/operations/{operation.operation_id}"
    return AcceptedOperation(**asdict(operation))


@router.get(
    "/projects/{project_id}/resources",
    response_model=ResourcePage,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def resources(
    project_id: UUID,
    access: Access,
    module: FromDishka[DeveloperPlatformModule],
    after: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ResourcePage:
    message = ReadResources(access=access, project_id=project_id, after=after, limit=limit)
    result = await module.query(message)
    return result.on_match(
        lambda rows: ResourcePage(
            items=[ResourceView.model_validate(asdict(row)) for row in rows],
            next_after=rows[-1].id if len(rows) == limit else None,
        ),
        raise_application_error,
    )


@router.get(
    "/resources/{resource_id}",
    response_model=ResourceView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def resource(
    resource_id: UUID, access: Access, module: FromDishka[DeveloperPlatformModule]
) -> ResourceView:
    message = ReadResource(access=access, resource_id=resource_id)
    result = await module.query(message)
    return result.on_match(
        lambda value: ResourceView.model_validate(asdict(value)), raise_application_error
    )


@router.post(
    "/resources/{resource_id}/renew",
    response_model=ResourceView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def renew(
    resource_id: UUID,
    command: RenewRequest,
    access: Access,
    module: FromDishka[DeveloperPlatformModule],
) -> ResourceView:
    message = RenewDatabase(
        access=access,
        resource_id=resource_id,
        expected_revision=command.expected_revision,
        expires_at=command.expires_at,
    )
    result = await module.execute(message)
    return result.on_match(
        lambda value: ResourceView.model_validate(asdict(value)), raise_application_error
    )


@router.delete(
    "/resources/{resource_id}",
    response_model=AcceptedOperation,
    status_code=202,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def delete_resource(
    resource_id: UUID, access: Access, module: FromDishka[DeveloperPlatformModule]
) -> AcceptedOperation:
    message = DeleteDatabase(access=access, resource_id=resource_id)
    result = await module.execute(message)
    return result.on_match(
        lambda operation_id: AcceptedOperation(resource_id=resource_id, operation_id=operation_id),
        raise_application_error,
    )


@router.post(
    "/resources/{resource_id}/connection",
    response_model=ConnectionView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def connection(
    resource_id: UUID, access: Access, module: FromDishka[DeveloperPlatformModule]
) -> ConnectionView:
    message = ReadDatabaseConnection(access=access, resource_id=resource_id)
    result = await module.query(message)
    return result.on_match(
        lambda value: ConnectionView.model_validate(asdict(value)), raise_application_error
    )


@router.get(
    "/projects/{project_id}/activity",
    response_model=ActivityPage,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def activity(
    project_id: UUID, access: Access, module: FromDishka[DeveloperPlatformModule]
) -> ActivityPage:
    message = ReadResourceActivity(access=access, project_id=project_id)
    result = await module.query(message)
    return result.on_match(
        lambda rows: ActivityPage(items=[ActivityView.model_validate(asdict(row)) for row in rows]),
        raise_application_error,
    )
