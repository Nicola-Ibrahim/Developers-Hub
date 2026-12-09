from hub.application.integrations.list_repository_members.query import ListRepositoryMembersQuery
from hub.application.interfaces.integrations import IntegrationRepository, RepositoryMember
from shared.mediator import query_handler


@query_handler(ListRepositoryMembersQuery)
class ListRepositoryMembersHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListRepositoryMembersQuery) -> tuple[RepositoryMember, ...]:
        assert query.project_id is not None
        return await self.repository.list_repository_members(
            project_id=query.project_id, repository_id=query.repository_id
        )
