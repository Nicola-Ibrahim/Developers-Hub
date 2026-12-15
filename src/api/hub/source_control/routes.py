"""Project-scoped GitHub connector, repository, and access routes."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import SecretBytes

from api.core.dependencies import BrowserIdentity, ProjectCredentials
from api.core.errors import APIError, application_error, error_responses, raise_application_error
from api.hub.source_control.schemas import (
    AvailableRepositoryView,
    ConnectRepositoryRequest,
    CreatePrivateRepositoryRequest,
    RepositoryAccessRequest,
    RepositoryMemberView,
    RepositoryView,
    SourceControlConnectionView,
    SourcePreparationRequest,
    SourcePreparationView,
)
from api.hub.source_control.webhooks import router as github_webhooks_router
from api.settings.config import APISettings, BrowserCookiePolicy
from hub.application.interfaces.source_control import MAX_SOURCE_ARCHIVE_BYTES
from hub.application.shared.errors import HubApplicationError
from hub.application.source_control.connections.authorize import StartGitHubConnectionCommand
from hub.application.source_control.connections.complete import CompleteGitHubConnectionCommand
from hub.application.source_control.connections.disconnect import DisconnectGitHubCommand
from hub.application.source_control.connections.queries import (
    ListSourceControlConnectionsQuery,
)
from hub.application.source_control.repositories.access import (
    GrantRepositoryAccessCommand,
    RevokeRepositoryAccessCommand,
)
from hub.application.source_control.repositories.connect import ConnectRepositoryCommand
from hub.application.source_control.repositories.create import CreatePrivateRepositoryCommand
from hub.application.source_control.repositories.disconnect import DisconnectRepositoryCommand
from hub.application.source_control.repositories.queries import (
    GetRepositoryQuery,
    ListAvailableRepositoriesQuery,
    ListRepositoriesQuery,
    ListRepositoryMembersQuery,
)
from hub.application.source_control.source.import_source import (
    PublishSourceImportCommand,
    PublishSourceImportResult,
)
from hub.application.source_control.source.inspection import (
    ReviewSourceImportQuery,
    SourceImportReviewResult,
)
from hub.application.source_control.source.preparation import (
    GetSourcePreparationQuery,
    RequestSourcePreparationCommand,
)
from hub.contracts import HubFacade

router = APIRouter(tags=["source control"])
router.include_router(github_webhooks_router)


_GITHUB_PKCE_COOKIE = "ownlayer_github_pkce"
_GITHUB_CALLBACK_PATH = "/api/v1/source-control/github/complete"


@router.post(
    "/projects/{project_id}/connectors/github/authorization",
    responses=error_responses(401, 403, 503),
)
@inject
async def start_github_connection(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    cookie_policy: FromDishka[BrowserCookiePolicy],
) -> Response:
    command = StartGitHubConnectionCommand(project_id=project_id, now=datetime.now(UTC))
    result = await module.execute(command)
    value = result.on_match(lambda item: item, raise_application_error)
    response = JSONResponse({"authorization_url": value.authorization_url})
    response.set_cookie(
        _GITHUB_PKCE_COOKIE,
        value.pkce_verifier.get_secret_value(),
        httponly=True,
        secure=cookie_policy.secure,
        samesite="lax",
        path=_GITHUB_CALLBACK_PATH,
        max_age=600,
    )
    return response


@router.get(
    "/source-control/github/complete",
    include_in_schema=True,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def complete_github_connection(
    request: Request,
    response: Response,
    _identity: BrowserIdentity,
    module: FromDishka[HubFacade],
    api_settings: FromDishka[APISettings],
    cookie_policy: FromDishka[BrowserCookiePolicy],
    state: str,
    installation_id: int | None = Query(default=None, gt=0),
    code: str | None = None,
    error: str | None = None,
) -> Response:
    try:
        project_id = UUID(state.split(".", 1)[0])
    except (ValueError, IndexError):
        raise APIError(
            400, "github_state_invalid", "GitHub authorization state is invalid"
        ) from None
    verifier = request.cookies.get(_GITHUB_PKCE_COOKIE)
    command = CompleteGitHubConnectionCommand(
        project_id=project_id,
        state=state,
        installation_id=installation_id,
        code=code,
        verifier=verifier,
        rejected=error is not None,
        now=datetime.now(UTC),
    )
    result = await module.execute(command)
    value = result.on_match(lambda item: item, raise_application_error)
    if value.authorization_url is not None:
        return Response(status_code=303, headers={"Location": value.authorization_url})
    target = f"{api_settings.frontend_origin}/projects/{project_id}"
    if value.rejected:
        target = f"{target}?github=cancelled"
    response.status_code = 303
    response.headers["Location"] = target
    response.delete_cookie(
        _GITHUB_PKCE_COOKIE,
        path=_GITHUB_CALLBACK_PATH,
        secure=cookie_policy.secure,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/projects/{project_id}/connectors", response_model=list[SourceControlConnectionView])
@inject
async def list_connectors(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[HubFacade]
) -> list[SourceControlConnectionView]:
    query = ListSourceControlConnectionsQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            SourceControlConnectionView.model_validate(value.model_dump()) for value in result.items
        ],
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
    command = DisconnectGitHubCommand(project_id=project_id, connector_id=connector_id)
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
