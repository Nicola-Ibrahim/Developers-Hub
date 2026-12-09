from hub.application.integrations.list_available_repositories.query import (
    ListAvailableRepositoriesQuery,
)
from hub.application.interfaces.integrations import (
    AvailableRepository,
    GitHubProvider,
    IntegrationRepository,
)
from shared.mediator import query_handler


@query_handler(ListAvailableRepositoriesQuery)
class ListAvailableRepositoriesHandler:
    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def execute(
        self, query: ListAvailableRepositoriesQuery
    ) -> tuple[AvailableRepository, ...]:
        assert query.project_id is not None
        credential = await self.repository.get_connector_credential(
            project_id=query.project_id, connector_id=query.connector_id
        )
        if credential.connector.project_id != query.project_id:
            raise ValueError("Connector project mismatch")
        return await self.github.list_repositories(credential.access_token)
