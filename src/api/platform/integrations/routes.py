"""Project-scoped GitHub connector, repository, and access routes."""

from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Response, status

from api.core.dependencies import ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.platform.integrations.schemas import (
    AvailableRepositoryView,
    ConnectorView,
    ConnectProviderRequest,
    ConnectRepositoryRequest,
    RepositoryAccessRequest,
    RepositoryMemberView,
    RepositoryView,
)
from hub.application.integrations.connect_provider.command import ConnectProviderCommand
from hub.application.integrations.connect_repository.command import ConnectRepositoryCommand
from hub.application.integrations.disconnect_provider.command import DisconnectProviderCommand
from hub.application.integrations.disconnect_repository.command import DisconnectRepositoryCommand
from hub.application.integrations.get_repository.query import GetRepositoryQuery
from hub.application.integrations.grant_repository_access.command import (
    GrantRepositoryAccessCommand,
)
from hub.application.integrations.list_available_repositories.query import (
    ListAvailableRepositoriesQuery,
)
from hub.application.integrations.list_connectors.query import ListConnectorsQuery
from hub.application.integrations.list_repositories.query import ListRepositoriesQuery
from hub.application.integrations.list_repository_members.query import ListRepositoryMembersQuery
from hub.application.integrations.revoke_repository_access.command import (
    RevokeRepositoryAccessCommand,
)
from hub.application.interfaces.module import PlatformModule

router = APIRouter(tags=["integrations"])


@router.post(
    "/projects/{project_id}/connectors/github",
    response_model=ConnectorView,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 409, 422, 503),
)
@inject
async def connect_github(
    project_id: UUID,
    _credentials: ProjectCredentials,
    body: ConnectProviderRequest,
    module: FromDishka[PlatformModule],
) -> ConnectorView:
    command = ConnectProviderCommand(
        project_id=project_id,
        access_token=body.access_token,
        now=datetime.now(UTC),
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: ConnectorView.model_validate(asdict(value)), raise_application_error
    )


@router.get("/projects/{project_id}/connectors", response_model=list[ConnectorView])
@inject
async def list_connectors(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[PlatformModule]
) -> list[ConnectorView]:
    query = ListConnectorsQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda values: [ConnectorView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )


@router.delete(
    "/projects/{project_id}/connectors/{connector_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def disconnect_github(
    project_id: UUID,
    connector_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> Response:
    command = DisconnectProviderCommand(project_id=project_id, connector_id=connector_id)
    result = await module.execute(command)
    result.on_match(lambda _: None, raise_application_error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/projects/{project_id}/connectors/{connector_id}/repositories/available",
    response_model=list[AvailableRepositoryView],
)
@inject
async def available_repositories(
    project_id: UUID,
    connector_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> list[AvailableRepositoryView]:
    query = ListAvailableRepositoriesQuery(project_id=project_id, connector_id=connector_id)
    result = await module.query(query)
    return result.on_match(
        lambda values: [AvailableRepositoryView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/repositories",
    response_model=RepositoryView,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def connect_repository(
    project_id: UUID,
    body: ConnectRepositoryRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> RepositoryView:
    command = ConnectRepositoryCommand(
        project_id=project_id,
        connector_id=body.connector_id,
        provider_repository_id=body.provider_repository_id,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: RepositoryView.model_validate(asdict(value)), raise_application_error
    )


@router.get("/projects/{project_id}/repositories", response_model=list[RepositoryView])
@inject
async def list_repositories(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[PlatformModule]
) -> list[RepositoryView]:
    query = ListRepositoriesQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda values: [RepositoryView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )


@router.get("/projects/{project_id}/repositories/{repository_id}", response_model=RepositoryView)
@inject
async def get_repository(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> RepositoryView:
    query = GetRepositoryQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: RepositoryView.model_validate(asdict(value)), raise_application_error
    )


@router.delete(
    "/projects/{project_id}/repositories/{repository_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def disconnect_repository(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> Response:
    command = DisconnectRepositoryCommand(project_id=project_id, repository_id=repository_id)
    result = await module.execute(command)
    result.on_match(lambda _: None, raise_application_error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/projects/{project_id}/repositories/{repository_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def grant_repository_access(
    project_id: UUID,
    repository_id: UUID,
    user_id: UUID,
    body: RepositoryAccessRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> Response:
    command = GrantRepositoryAccessCommand(
        project_id=project_id,
        repository_id=repository_id,
        user_id=user_id,
        role=body.role,
    )
    result = await module.execute(command)
    result.on_match(lambda _: None, raise_application_error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/projects/{project_id}/repositories/{repository_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def revoke_repository_access(
    project_id: UUID,
    repository_id: UUID,
    user_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> Response:
    command = RevokeRepositoryAccessCommand(
        project_id=project_id,
        repository_id=repository_id,
        user_id=user_id,
    )
    result = await module.execute(command)
    result.on_match(lambda _: None, raise_application_error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/members",
    response_model=list[RepositoryMemberView],
)
@inject
async def list_repository_members(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> list[RepositoryMemberView]:
    query = ListRepositoryMembersQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda values: [RepositoryMemberView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )
