from hub.application.integrations.list_repositories.query import ListRepositoriesQuery
from hub.application.interfaces.integrations import IntegrationRepository, RepositoryDetails
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import query_handler


@query_handler(ListRepositoriesQuery)
class ListRepositoriesHandler:
    def __init__(
        self, repository: IntegrationRepository, principal: AuthenticatedPrincipal
    ) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListRepositoriesQuery) -> tuple[RepositoryDetails, ...]:
        assert query.project_id is not None
        assert query.visibility is not None
        return await self.repository.list_repositories(
            project_id=query.project_id,
            user_id=self.principal.user_id,
            visibility=query.visibility,
        )
