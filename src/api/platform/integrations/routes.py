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
from hub.application.integrations.connect_provider.command import ConnectProvider
from hub.application.integrations.connect_repository.command import ConnectRepository
from hub.application.integrations.disconnect_provider.command import DisconnectProvider
from hub.application.integrations.disconnect_repository.command import DisconnectRepository
from hub.application.integrations.get_repository.query import GetRepository
from hub.application.integrations.grant_repository_access.command import GrantRepositoryAccess
from hub.application.integrations.list_available_repositories.query import (
    ListAvailableRepositories,
)
from hub.application.integrations.list_connectors.query import ListConnectors
from hub.application.integrations.list_repositories.query import ListRepositories
from hub.application.integrations.list_repository_members.query import ListRepositoryMembers
from hub.application.integrations.revoke_repository_access.command import RevokeRepositoryAccess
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
    result = await module.execute(
        ConnectProvider(
            project_id=project_id,
            access_token=body.access_token,
            now=datetime.now(UTC),
        )
    )
    return result.on_match(
        lambda value: ConnectorView.model_validate(asdict(value)), raise_application_error
    )


@router.get("/projects/{project_id}/connectors", response_model=list[ConnectorView])
@inject
async def list_connectors(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[PlatformModule]
) -> list[ConnectorView]:
    result = await module.query(ListConnectors(project_id=project_id))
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
    result = await module.execute(
        DisconnectProvider(project_id=project_id, connector_id=connector_id)
    )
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
    result = await module.query(
        ListAvailableRepositories(project_id=project_id, connector_id=connector_id)
    )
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
    result = await module.execute(
        ConnectRepository(
            project_id=project_id,
            connector_id=body.connector_id,
            provider_repository_id=body.provider_repository_id,
        )
    )
    return result.on_match(
        lambda value: RepositoryView.model_validate(asdict(value)), raise_application_error
    )


@router.get("/projects/{project_id}/repositories", response_model=list[RepositoryView])
@inject
async def list_repositories(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[PlatformModule]
) -> list[RepositoryView]:
    result = await module.query(ListRepositories(project_id=project_id))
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
    result = await module.query(GetRepository(project_id=project_id, repository_id=repository_id))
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
    result = await module.execute(
        DisconnectRepository(project_id=project_id, repository_id=repository_id)
    )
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
    result = await module.execute(
        GrantRepositoryAccess(
            project_id=project_id,
            repository_id=repository_id,
            user_id=user_id,
            role=body.role,
        )
    )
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
    result = await module.execute(
        RevokeRepositoryAccess(
            project_id=project_id,
            repository_id=repository_id,
            user_id=user_id,
        )
    )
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
    result = await module.query(
        ListRepositoryMembers(project_id=project_id, repository_id=repository_id)
    )
    return result.on_match(
        lambda values: [RepositoryMemberView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )
