from hub.application.integrations.list_provider_integrations.query import (
    ListProviderIntegrationsQuery,
)
from hub.application.interfaces.integrations import (
    IntegrationRepository,
    ProviderIntegrationDetails,
)
from shared.mediator import query_handler


@query_handler(ListProviderIntegrationsQuery)
class ListProviderIntegrationsHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(
        self, query: ListProviderIntegrationsQuery
    ) -> tuple[ProviderIntegrationDetails, ...]:
        assert query.project_id is not None
        return await self.repository.list_provider_integrations(project_id=query.project_id)
