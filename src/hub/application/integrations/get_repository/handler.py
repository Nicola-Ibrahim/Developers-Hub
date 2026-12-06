from hub.application.integrations.get_repository.query import GetRepository
from hub.application.interfaces.integrations import IntegrationRepository, RepositoryDetails
from hub.application.shared.errors import PlatformRequestError
from shared.mediator import QueryHandler


class GetRepositoryHandler(QueryHandler[GetRepository]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetRepository) -> RepositoryDetails:
        repository = await self.repository.get_repository(
            project_id=query.access.project_id,
            repository_id=query.repository_id,
            user_id=query.access.user_id,
        )
        if repository is None:
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )
        return repository
