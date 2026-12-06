from hub.application.integrations.get_repository.query import GetRepositoryQuery
from hub.application.interfaces.integrations import IntegrationRepository, RepositoryDetails
from hub.application.shared.errors import PlatformRequestError
from shared.mediator import QueryHandler


class GetRepositoryHandler(QueryHandler[GetRepositoryQuery]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetRepositoryQuery) -> RepositoryDetails:
        assert query.project_id is not None
        assert query.actor_id is not None
        repository = await self.repository.get_repository(
            project_id=query.project_id,
            repository_id=query.repository_id,
            user_id=query.actor_id,
        )
        if repository is None:
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )
        return repository
