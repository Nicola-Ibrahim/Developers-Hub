from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    GitHubProvider,
    GitHubRepository,
    IntegrationRepository,
)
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
        credential = await self.repository.get_provider_credential(
            project_id=query.project_id, connector_id=query.connector_id
        )
        github = self.github

        async def invoke() -> ListAvailableRepositoriesResult:
            repositories = await github.list_repositories(credential.access_token)
            return ListAvailableRepositoriesResult(
                items=tuple(self._result(repository) for repository in repositories)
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
