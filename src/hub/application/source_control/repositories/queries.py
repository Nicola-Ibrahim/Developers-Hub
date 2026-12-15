"""Project-scoped source-control and connected-repository queries."""

import asyncio
from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.source_control import (
    ConnectedRepositoryRepository,
    GitHubAuthorizationProvider,
    GitHubDeliveryProvider,
    GitHubInstallation,
    GitHubRepository,
    GitHubRepositoryProvider,
    RepositoryProviderAccess,
    SourceControlConnectionRepository,
    SourceControlQueries,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.application.source_control.connections.queries import (
    get_github_authorizing_user,
    get_github_connection_access,
)
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Query, external_query_handler, query_handler


async def get_repository_provider_access(
    queries: SourceControlQueries, *, project_id: UUID, repository_id: UUID
) -> RepositoryProviderAccess:
    context = await queries.get_repository_provider_context(
        project_id=project_id, repository_id=repository_id
    )
    if context is None:
        raise HubApplicationError(
            "repository_not_found", "Connected repository was not found", kind="not_found"
        )
    if not context.repository_connected:
        raise HubApplicationError(
            "repository_disconnected",
            "The connected repository is disconnected",
            kind="unavailable",
        )
    if context.connector_connected is None:
        raise HubApplicationError(
            "connector_not_found", "GitHub connector was not found", kind="not_found"
        )
    if not context.connector_connected:
        raise HubApplicationError(
            "connector_disconnected", "The GitHub connector is disconnected", kind="unavailable"
        )
    if context.installation_id is None:
        raise HubApplicationError(
            "connector_credential_unavailable",
            "The GitHub connector credential is unavailable",
            kind="unavailable",
        )
    return RepositoryProviderAccess(
        context.repository_slug, GitHubInstallation(context.installation_id)
    )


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
    def __init__(
        self,
        connections: SourceControlConnectionRepository,
        repositories: ConnectedRepositoryRepository,
        github_repositories: GitHubRepositoryProvider,
        github_authorization: GitHubAuthorizationProvider,
    ) -> None:
        self.connections = connections
        self.repositories = repositories
        self.github_repositories = github_repositories
        self.github_authorization = github_authorization

    async def prepare_external(
        self, query: ListAvailableRepositoriesQuery
    ) -> ExternalCall[ListAvailableRepositoriesResult]:
        integration, credential = await get_github_connection_access(
            self.connections, project_id=query.project_id, connector_id=query.connector_id
        )
        github_user_id, github_user_login = get_github_authorizing_user(integration)
        connected_ids = await self.repositories.connected_provider_repository_ids(
            project_id=query.project_id, connector_id=query.connector_id
        )
        github_repositories = self.github_repositories
        github_authorization = self.github_authorization

        async def invoke() -> ListAvailableRepositoriesResult:
            repositories = await github_repositories.list_repositories(credential)
            candidates = tuple(
                repository
                for repository in repositories
                if repository.provider_repository_id not in connected_ids
            )
            available: list[AvailableRepositoryResult] = []
            for offset in range(0, len(candidates), 8):
                batch = candidates[offset : offset + 8]
                permissions = await asyncio.gather(
                    *(
                        github_authorization.has_repository_write_access(
                            credential,
                            repository.slug,
                            github_user_id,
                            github_user_login,
                        )
                        for repository in batch
                    )
                )
                available.extend(
                    self._result(repository)
                    for repository, has_write_access in zip(batch, permissions, strict=True)
                    if has_write_access
                )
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


class ListRepositoriesResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[GetRepositoryResult, ...]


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


class BranchResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str
    commit_sha: str


class ListBranchesResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[BranchResult, ...]


class ListBranchesQuery(BaseModel, Query[ListBranchesResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.branches.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@external_query_handler(ListBranchesQuery)
class ListBranchesHandler:
    def __init__(self, integrations: SourceControlQueries, github: GitHubDeliveryProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(self, query: ListBranchesQuery) -> ExternalCall[ListBranchesResult]:
        access = await get_repository_provider_access(
            self.integrations, project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> ListBranchesResult:
            branches = await github.list_branches(access.installation, access.slug)
            return ListBranchesResult(
                items=tuple(
                    BranchResult(name=branch.name, commit_sha=branch.commit_sha)
                    for branch in branches
                )
            )

        return ExternalCall(invoke)
