"""Infrastructure resource request, inventory and lifecycle routes."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Request, Response

from api.core.dependencies import ProjectCredentials, TargetCredentials
from api.core.errors import error_responses, raise_application_error
from api.core.pagination import (
    DEFAULT_PAGE_SIZE,
    PageLimit,
    decode_cursor,
    encode_cursor,
)
from api.hub.resources.schemas import (
    AcceptedResourceOperation,
    ConnectionView,
    RenewRequest,
    ResourcePage,
    ResourceRequest,
    ResourceStatus,
    ResourceView,
    VirtualMachineEndpointView,
)
from hub.application.resources.delete_resource import (
    DeleteResourceCommand,
)
from hub.application.resources.get_resource import (
    GetResourceQuery,
)
from hub.application.resources.get_virtual_machine_endpoint import (
    GetVirtualMachineEndpointQuery,
)
from hub.application.resources.list_resources import (
    ListResourcesQuery,
)
from hub.application.resources.read_connection import (
    GetDatabaseConnectionQuery,
)
from hub.application.resources.renew_resource_lease import (
    RenewResourceLeaseCommand,
)
from hub.application.resources.request_resource import (  # noqa: E501
    RequestResourceCommand,
    ResourceRequestInput,
)
from hub.contracts import HubFacade

router = APIRouter()


@router.post(
    "/projects/{project_id}/resources",
    operation_id="request_database_api_v1_projects__project_id__resources_post",
    summary="Request Resource",
    response_model=AcceptedResourceOperation,
    status_code=202,
    responses={
        **error_responses(400, 401, 403, 404, 409, 422, 503),
        202: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
    tags=["resources"],
)
@inject
async def request_resource(
    project_id: UUID,
    body: ResourceRequest,
    request: Request,
    response: Response,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    idempotency_key: Annotated[
        str, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    ],
) -> AcceptedResourceOperation:
    command = RequestResourceCommand(
        project_id=project_id,
        request=ResourceRequestInput(**body.model_dump()),
        idempotency_key=idempotency_key,
    )
    result = await module.execute(command)

    operation = result.on_match(lambda value: value, raise_application_error)
    status_url = str(request.app.url_path_for("operation", operation_id=operation.operation_id))
    events_url = str(
        request.app.url_path_for("operation_events", operation_id=operation.operation_id)
    )
    response.headers["Location"] = status_url
    return AcceptedResourceOperation(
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
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    cursor: str | None = None,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    status: ResourceStatus | None = None,
) -> ResourcePage:
    after = decode_cursor(cursor, UUID)
    query = ListResourcesQuery(
        project_id=project_id,
        after=after[0] if after else None,
        limit=limit,
        status=status.value if status is not None else None,
    )
    result = await module.query(query)
    return result.on_match(
        lambda result: ResourcePage(
            items=[ResourceView.model_validate(row.model_dump()) for row in result.items[:limit]],
            next_cursor=(
                encode_cursor(str(result.items[limit - 1].id))
                if len(result.items) > limit
                else None
            ),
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
    resource_id: UUID, _credentials: TargetCredentials, module: FromDishka[HubFacade]
) -> ResourceView:
    query = GetResourceQuery(resource_id=resource_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: ResourceView.model_validate(value.model_dump()), raise_application_error
    )


@router.get(
    "/projects/{project_id}/resources/{resource_id}/endpoint",
    response_model=VirtualMachineEndpointView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["resources"],
)
@inject
async def virtual_machine_endpoint(
    project_id: UUID,
    resource_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> VirtualMachineEndpointView:
    query = GetVirtualMachineEndpointQuery(project_id=project_id, resource_id=resource_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: VirtualMachineEndpointView.model_validate(value.model_dump()),
        raise_application_error,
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
    body: RenewRequest,
    _credentials: TargetCredentials,
    module: FromDishka[HubFacade],
) -> ResourceView:
    command = RenewResourceLeaseCommand(
        resource_id=resource_id,
        expected_revision=body.expected_revision,
        expires_at=body.expires_at,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: ResourceView.model_validate(value.model_dump()), raise_application_error
    )


@router.delete(
    "/resources/{resource_id}",
    response_model=AcceptedResourceOperation,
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
    _credentials: TargetCredentials,
    module: FromDishka[HubFacade],
) -> AcceptedResourceOperation:
    command = DeleteResourceCommand(resource_id=resource_id)
    result = await module.execute(command)
    accepted = result.on_match(
        lambda value: AcceptedResourceOperation(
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
    resource_id: UUID, _credentials: TargetCredentials, module: FromDishka[HubFacade]
) -> ConnectionView:
    query = GetDatabaseConnectionQuery(resource_id=resource_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: ConnectionView.model_validate(value.model_dump()), raise_application_error
    )
