"""Database request, inventory and lifecycle routes."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import AwareDatetime

from api.core.dependencies import ProjectAccess, TargetAccess
from api.core.errors import APIError, error_responses, raise_application_error
from api.core.pagination import (
    DEFAULT_PAGE_SIZE,
    PageLimit,
    decode_cursor,
    encode_cursor,
    parse_cursor_timestamp,
)
from api.platform.resources.schemas import (
    AcceptedWork,
    ActivityPage,
    ActivityView,
    ConnectionView,
    RenewRequest,
    ResourcePage,
    ResourceRequest,
    ResourceStatus,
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

router = APIRouter()


@router.post(
    "/projects/{project_id}/resources",
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["resources"],
)
@inject
async def request_database(
    project_id: UUID,
    command: ResourceRequest,
    request: Request,
    response: Response,
    access: ProjectAccess,
    module: FromDishka[DeveloperPlatformModule],
    idempotency_key: Annotated[
        str, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    ],
) -> AcceptedWork:
    message = RequestTemporaryDatabase(
        access=access,
        request=DatabaseRequest(project_id=project_id, **command.model_dump()),
        idempotency_key=idempotency_key,
        now=datetime.now(UTC),
    )
    result = await module.execute(message)

    operation = result.on_match(lambda value: value, raise_application_error)
    status_url = str(request.app.url_path_for("operation", operation_id=operation.operation_id))
    events_url = str(
        request.app.url_path_for("operation_events", operation_id=operation.operation_id)
    )
    response.headers["Location"] = status_url
    return AcceptedWork(
        work_id=operation.operation_id,
        work_type="resource_operation",
        resource_id=operation.resource_id,
        operation_id=operation.operation_id,
        status=operation.status,
        status_url=status_url,
        events_url=events_url,
    )


@router.get(
    "/projects/{project_id}/resources",
    response_model=ResourcePage,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def resources(
    project_id: UUID,
    access: ProjectAccess,
    module: FromDishka[DeveloperPlatformModule],
    cursor: str | None = None,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    status: ResourceStatus | None = None,
) -> ResourcePage:
    after = decode_cursor(cursor, UUID)
    message = ReadResources(
        access=access,
        project_id=project_id,
        after=after[0] if after else None,
        limit=limit,
        status=status.value if status is not None else None,
    )
    result = await module.query(message)
    return result.on_match(
        lambda rows: ResourcePage(
            items=[ResourceView.model_validate(asdict(row)) for row in rows[:limit]],
            next_cursor=encode_cursor(str(rows[limit - 1].id)) if len(rows) > limit else None,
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
    resource_id: UUID, access: TargetAccess, module: FromDishka[DeveloperPlatformModule]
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
    access: TargetAccess,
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
    response_model=AcceptedWork,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["resources"],
)
@inject
async def delete_resource(
    resource_id: UUID,
    request: Request,
    response: Response,
    access: TargetAccess,
    module: FromDishka[DeveloperPlatformModule],
) -> AcceptedWork:
    message = DeleteDatabase(access=access, resource_id=resource_id)
    result = await module.execute(message)
    accepted = result.on_match(
        lambda value: AcceptedWork(
            work_id=value.operation_id,
            work_type="resource_operation",
            resource_id=value.resource_id,
            operation_id=value.operation_id,
            status=value.status,
            status_url=str(request.app.url_path_for("operation", operation_id=value.operation_id)),
            events_url=str(
                request.app.url_path_for("operation_events", operation_id=value.operation_id)
            ),
        ),
        raise_application_error,
    )
    response.headers["Location"] = accepted.status_url
    return accepted


@router.post(
    "/resources/{resource_id}/connection",
    response_model=ConnectionView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def connection(
    resource_id: UUID, access: TargetAccess, module: FromDishka[DeveloperPlatformModule]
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
    project_id: UUID,
    access: ProjectAccess,
    module: FromDishka[DeveloperPlatformModule],
    cursor: str | None = None,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    event_type: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
) -> ActivityPage:
    if since is not None and until is not None and since > until:
        raise APIError(422, "invalid_time_range", "since must be at or before until")
    message = ReadResourceActivity(
        access=access,
        project_id=project_id,
        limit=limit,
        after=decode_cursor(cursor, parse_cursor_timestamp, UUID),
        event_type=event_type,
        since=since,
        until=until,
    )
    result = await module.query(message)
    return result.on_match(
        lambda rows: ActivityPage(
            items=[ActivityView.model_validate(asdict(row)) for row in rows[:limit]],
            next_cursor=encode_cursor(
                rows[limit - 1].created_at.isoformat(), str(rows[limit - 1].id)
            )
            if len(rows) > limit
            else None,
        ),
        raise_application_error,
    )
