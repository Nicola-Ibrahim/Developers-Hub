from typing import ClassVar

from hub.application.integrations.list_available_repositories.query import (
    ListAvailableRepositoriesQuery,
)
from hub.application.interfaces.integrations import (
    AvailableRepository,
    GitHubProvider,
    IntegrationRepository,
    ProviderIntegrationCredential,
)
from shared.mediator import query_handler


@query_handler(ListAvailableRepositoriesQuery)
class ListAvailableRepositoriesHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def execute(
        self, query: ListAvailableRepositoriesQuery
    ) -> tuple[AvailableRepository, ...]:
        credential = await self.prepare_external(query)
        return await self.execute_external(query, credential)

    async def prepare_external(
        self, query: ListAvailableRepositoriesQuery
    ) -> ProviderIntegrationCredential:
        assert query.project_id is not None
        credential = await self.repository.get_provider_integration_credential(
            project_id=query.project_id, connector_id=query.connector_id
        )
        return credential

    async def execute_external(
        self, query: ListAvailableRepositoriesQuery, prepared: object
    ) -> tuple[AvailableRepository, ...]:
        if not isinstance(prepared, ProviderIntegrationCredential):
            raise TypeError("Provider repository discovery requires connector credentials.")
        return await self.github.list_repositories(prepared.access_token)
