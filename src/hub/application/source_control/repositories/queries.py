"""Project-scoped source-control and connected-repository queries."""

from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.source_control import (
    GitHubInstallation,
    GitHubProvider,
    GitHubRepository,
    SourceControlQueries,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Query, external_query_handler, query_handler


class AvailableRepositoryResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    private: bool


class ListAvailableRepositoriesResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[AvailableRepositoryResult, ...]


class ListAvailableRepositoriesQuery(BaseModel, Query[ListAvailableRepositoriesResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.repositories.available.list", resource="repository"
    )

    project_id: UUID
    connector_id: UUID


@external_query_handler(ListAvailableRepositoriesQuery)
class ListAvailableRepositoriesHandler:
    def __init__(self, repository: SourceControlRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def prepare_external(
        self, query: ListAvailableRepositoriesQuery
    ) -> ExternalCall[ListAvailableRepositoriesResult]:
        integration = await self.repository.get_source_control_connection(
            project_id=query.project_id, connector_id=query.connector_id
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        if not integration.connected:
            raise HubApplicationError(
                "connector_disconnected",
                "The GitHub connector is disconnected",
                kind="unavailable",
            )
        if integration.github_user_login is None:
            raise HubApplicationError(
                "connector_user_identity_unavailable",
                "Reconnect GitHub to verify the authorizing user's repository access",
                kind="unavailable",
            )

        github_user_login = integration.github_user_login
        credential = (
            GitHubInstallation(integration.installation_id)
            if integration.installation_id is not None
            else None
        )
        if credential is None:
            raise HubApplicationError(
                "connector_credential_unavailable",
                "The GitHub connector credential is unavailable",
                kind="unavailable",
            )
        connected_ids = await self.repository.connected_provider_repository_ids(
            project_id=query.project_id, connector_id=query.connector_id
        )
        github = self.github

        async def invoke() -> ListAvailableRepositoriesResult:
            repositories = await github.list_repositories(credential)
            available: list[AvailableRepositoryResult] = []
            for provider_repository in repositories:
                if provider_repository.provider_repository_id in connected_ids:
                    continue
                if await github.has_repository_write_access(
                    credential, provider_repository.slug, github_user_login
                ):
                    available.append(self._result(provider_repository))
            return ListAvailableRepositoriesResult(items=tuple(available))

        return ExternalCall(invoke)

    @staticmethod
    def _result(repository: GitHubRepository) -> AvailableRepositoryResult:
        return AvailableRepositoryResult(
            provider_repository_id=repository.provider_repository_id,
            slug=repository.slug,
            web_url=repository.web_url,
            default_branch=repository.default_branch,
            private=repository.private,
        )


class GetRepositoryResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    connected: bool


class GetRepositoryQuery(BaseModel, Query[GetRepositoryResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.repositories.get", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@query_handler(GetRepositoryQuery)
class GetRepositoryHandler:
    def __init__(self, repository: SourceControlQueries) -> None:
        self.repository = repository

    async def execute(self, query: GetRepositoryQuery) -> GetRepositoryResult:
        repository = await self.repository.get_repository(
            project_id=query.project_id,
            repository_id=query.repository_id,
        )
        if repository is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        return repository


class RepositoryDetails(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    connected: bool


class ListRepositoriesResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[RepositoryDetails, ...]


class ListRepositoriesQuery(BaseModel, Query[ListRepositoriesResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.repositories.list", resource="repository"
    )

    project_id: UUID
    visibility: Literal["all", "assigned"] = "assigned"


@query_handler(ListRepositoriesQuery)
class ListRepositoriesHandler:
    def __init__(self, repository: SourceControlQueries, principal: AuthenticatedPrincipal) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListRepositoriesQuery) -> ListRepositoriesResult:
        return await self.repository.list_repositories(
            project_id=query.project_id,
            user_id=self.principal.user_id,
            visibility=query.visibility,
        )


class RepositoryMemberResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    user_id: UUID
    role: str


class ListRepositoryMembersResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[RepositoryMemberResult, ...]


class ListRepositoryMembersQuery(BaseModel, Query[ListRepositoryMembersResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.repository_access.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@query_handler(ListRepositoryMembersQuery)
class ListRepositoryMembersHandler:
    def __init__(self, repository: SourceControlQueries) -> None:
        self.repository = repository

    async def execute(self, query: ListRepositoryMembersQuery) -> ListRepositoryMembersResult:
        result = await self.repository.list_repository_members(
            project_id=query.project_id, repository_id=query.repository_id
        )
        if result is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        return result
