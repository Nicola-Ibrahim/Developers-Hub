from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    AvailableRepository,
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.interfaces.provider_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class ListAvailableRepositoriesQuery(BaseModel, Query[tuple[AvailableRepository, ...]]):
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
    ) -> ExternalCall[tuple[AvailableRepository, ...]]:
        credential = await self.repository.get_provider_integration_credential(
            project_id=query.project_id, connector_id=query.connector_id
        )
        github = self.github
        return ExternalCall(lambda: github.list_repositories(credential.access_token))
