from hub.application.integrations.list_connectors.query import ListConnectorsQuery
from hub.application.interfaces.integrations import ConnectorDetails, IntegrationRepository
from shared.mediator import query_handler


@query_handler(ListConnectorsQuery)
class ListConnectorsHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListConnectorsQuery) -> tuple[ConnectorDetails, ...]:
        assert query.project_id is not None
        return await self.repository.list_connectors(project_id=query.project_id)
