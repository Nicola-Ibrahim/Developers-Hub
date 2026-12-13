from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.integrations.repository_provider_access import get_provider_credential
from hub.application.interfaces.integrations import (
    GitHubProvider,
    GitHubRepository,
    IntegrationRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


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
        action="integrations.repositories.available.list", resource="repository"
    )

    project_id: UUID
    connector_id: UUID


@external_query_handler(ListAvailableRepositoriesQuery)
class ListAvailableRepositoriesHandler:
    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def prepare_external(
        self, query: ListAvailableRepositoriesQuery
    ) -> ExternalCall[ListAvailableRepositoriesResult]:
        integration = await self.repository.get_provider_integration(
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
        credential = await get_provider_credential(
            self.repository, project_id=query.project_id, connector_id=query.connector_id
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
            return ListAvailableRepositoriesResult(
                items=tuple(
                    self._result(repository)
                    for repository in repositories
                    if repository.provider_repository_id not in connected_ids
                )
            )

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
