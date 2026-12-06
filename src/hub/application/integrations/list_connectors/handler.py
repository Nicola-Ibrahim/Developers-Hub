from hub.application.integrations.list_connectors.query import ListConnectors
from hub.application.interfaces.integrations import ConnectorDetails, IntegrationRepository
from shared.mediator import QueryHandler


class ListConnectorsHandler(QueryHandler[ListConnectors]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListConnectors) -> tuple[ConnectorDetails, ...]:
        assert query.project_id is not None
        return await self.repository.list_connectors(project_id=query.project_id)
