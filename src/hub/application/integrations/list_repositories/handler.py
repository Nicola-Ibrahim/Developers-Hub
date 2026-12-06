from hub.application.integrations.list_repositories.query import ListRepositories
from hub.application.interfaces.integrations import IntegrationRepository, RepositoryDetails
from shared.mediator import QueryHandler


class ListRepositoriesHandler(QueryHandler[ListRepositories]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListRepositories) -> tuple[RepositoryDetails, ...]:
        return await self.repository.list_repositories(
            project_id=query.access.project_id, user_id=query.access.user_id
        )
