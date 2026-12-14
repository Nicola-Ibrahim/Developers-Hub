"""Project-scoped GitHub connector, repository, and access routes."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Query, Request, Response, status
from pydantic import SecretBytes

from api.core.dependencies import ProjectCredentials
from api.core.errors import application_error, error_responses, raise_application_error
from api.hub.integrations.schemas import (
    AvailableRepositoryView,
    ConnectorView,
    ConnectProviderRequest,
    ConnectRepositoryRequest,
    CreatePrivateRepositoryRequest,
    RepositoryAccessRequest,
    RepositoryMemberView,
    RepositoryView,
    SourcePreparationRequest,
    SourcePreparationView,
)
from api.hub.integrations.webhooks import router as github_webhooks_router
from hub.application.integrations.connect_provider import ConnectProviderCommand
from hub.application.integrations.connect_repository import ConnectRepositoryCommand
from hub.application.integrations.create_private_repository import CreatePrivateRepositoryCommand
from hub.application.integrations.disconnect_provider import DisconnectProviderCommand
from hub.application.integrations.disconnect_repository import DisconnectRepositoryCommand
from hub.application.integrations.get_repository import GetRepositoryQuery
from hub.application.integrations.grant_repository_access import (
    GrantRepositoryAccessCommand,
)
from hub.application.integrations.list_available_repositories import (
    ListAvailableRepositoriesQuery,
)
from hub.application.integrations.list_provider_integrations import (
    ListProviderIntegrationsQuery,
)
from hub.application.integrations.list_repositories import ListRepositoriesQuery
from hub.application.integrations.list_repository_members import ListRepositoryMembersQuery
from hub.application.integrations.publish_source_import import (
    PublishSourceImportCommand,
    PublishSourceImportResult,
)
from hub.application.integrations.review_source_import import (
    ReviewSourceImportQuery,
    SourceImportReviewResult,
)
from hub.application.integrations.revoke_repository_access import (
    RevokeRepositoryAccessCommand,
)
from hub.application.integrations.source_preparations import (
    GetSourcePreparationQuery,
    RequestSourcePreparationCommand,
)
from hub.application.interfaces.integrations import MAX_SOURCE_ARCHIVE_BYTES
from hub.application.shared.errors import HubApplicationError
from hub.contracts import HubFacade

router = APIRouter(tags=["integrations"])
router.include_router(github_webhooks_router)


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
    module: FromDishka[HubFacade],
) -> ConnectorView:
    command = ConnectProviderCommand(
        project_id=project_id,
        access_token=body.access_token,
        installation_id=body.installation_id,
        now=datetime.now(UTC),
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: ConnectorView.model_validate(value.model_dump()), raise_application_error
    )


@router.get("/projects/{project_id}/connectors", response_model=list[ConnectorView])
@inject
async def list_connectors(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[HubFacade]
) -> list[ConnectorView]:
    query = ListProviderIntegrationsQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [ConnectorView.model_validate(value.model_dump()) for value in result.items],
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
    module: FromDishka[HubFacade],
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
    module: FromDishka[HubFacade],
) -> list[AvailableRepositoryView]:
    query = ListAvailableRepositoriesQuery(project_id=project_id, connector_id=connector_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            AvailableRepositoryView.model_validate(value.model_dump()) for value in result.items
        ],
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/source-preparations",
    response_model=SourcePreparationView,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def request_source_preparation(
    project_id: UUID,
    repository_id: UUID,
    body: SourcePreparationRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> SourcePreparationView:
    command = RequestSourcePreparationCommand(
        project_id=project_id,
        repository_id=repository_id,
        ref=body.ref,
        application_module=body.application_module,
        dependency_manifest_path=body.dependency_manifest_path,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: SourcePreparationView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/source-preparations/{preparation_id}",
    response_model=SourcePreparationView,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_source_preparation(
    project_id: UUID,
    preparation_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> SourcePreparationView:
    query = GetSourcePreparationQuery(
        project_id=project_id,
        preparation_id=preparation_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: SourcePreparationView.model_validate(value.model_dump()),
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
    module: FromDishka[HubFacade],
) -> RepositoryView:
    command = ConnectRepositoryCommand(
        project_id=project_id,
        connector_id=body.connector_id,
        provider_repository_id=body.provider_repository_id,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: RepositoryView.model_validate(value.model_dump()), raise_application_error
    )


@router.post(
    "/projects/{project_id}/repositories/create-private",
    response_model=RepositoryView,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def create_private_repository(
    project_id: UUID,
    body: CreatePrivateRepositoryRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> RepositoryView:
    command = CreatePrivateRepositoryCommand(
        project_id=project_id,
        connector_id=body.connector_id,
        name=body.name,
        description=body.description,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: RepositoryView.model_validate(
            {
                **value.model_dump(),
                "provider": "github",
            }
        ),
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/connectors/{connector_id}/source-import/review",
    response_model=SourceImportReviewResult,
    responses=error_responses(401, 403, 404, 413, 422, 503),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
@inject
async def review_source_import(
    project_id: UUID,
    connector_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    request: Request,
) -> SourceImportReviewResult:
    archive = bytearray()
    async for chunk in request.stream():
        if len(archive) + len(chunk) > MAX_SOURCE_ARCHIVE_BYTES:
            raise application_error(
                HubApplicationError(
                    "source_archive_too_large",
                    "Source archive exceeds the upload size limit",
                    kind="response_too_large",
                )
            )
        archive.extend(chunk)
    query = ReviewSourceImportQuery(
        project_id=project_id,
        connector_id=connector_id,
        archive=SecretBytes(bytes(archive)),
    )
    result = await module.query(query)
    return result.on_match(lambda value: value, raise_application_error)


@router.post(
    "/projects/{project_id}/connectors/{connector_id}/source-import/publish",
    response_model=PublishSourceImportResult,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 413, 422, 502, 503),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
@inject
async def publish_source_import(
    project_id: UUID,
    connector_id: UUID,
    request: Request,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    import_id: Annotated[UUID, Query()],
    archive_sha256: Annotated[str, Query(pattern=r"^[0-9a-f]{64}$")],
    repository_name: Annotated[
        str, Query(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    ],
    description: Annotated[str | None, Query(max_length=200)] = None,
    exclude_path: Annotated[tuple[str, ...], Query()] = (),
    approve_warning_path: Annotated[tuple[str, ...], Query()] = (),
) -> PublishSourceImportResult:
    archive = bytearray()
    async for chunk in request.stream():
        if len(archive) + len(chunk) > MAX_SOURCE_ARCHIVE_BYTES:
            raise application_error(
                HubApplicationError(
                    "source_archive_too_large",
                    "Source archive exceeds the upload size limit",
                    kind="response_too_large",
                )
            )
        archive.extend(chunk)
    command = PublishSourceImportCommand(
        project_id=project_id,
        connector_id=connector_id,
        import_id=import_id,
        archive_sha256=archive_sha256,
        repository_name=repository_name,
        description=description,
        exclude_paths=exclude_path,
        approved_warning_paths=approve_warning_path,
        archive=SecretBytes(bytes(archive)),
    )
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@router.get("/projects/{project_id}/repositories", response_model=list[RepositoryView])
@inject
async def list_repositories(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[HubFacade]
) -> list[RepositoryView]:
    query = ListRepositoriesQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            RepositoryView.model_validate(value.model_dump()) for value in result.items
        ],
        raise_application_error,
    )


@router.get("/projects/{project_id}/repositories/{repository_id}", response_model=RepositoryView)
@inject
async def get_repository(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> RepositoryView:
    query = GetRepositoryQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: RepositoryView.model_validate(value.model_dump()), raise_application_error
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
    module: FromDishka[HubFacade],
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
    module: FromDishka[HubFacade],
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
    module: FromDishka[HubFacade],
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
    module: FromDishka[HubFacade],
) -> list[RepositoryMemberView]:
    query = ListRepositoryMembersQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            RepositoryMemberView.model_validate(value.model_dump()) for value in result.items
        ],
        raise_application_error,
    )
