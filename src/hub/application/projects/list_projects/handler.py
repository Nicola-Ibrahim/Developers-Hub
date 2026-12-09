from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.list_projects.query import ListProjectsQuery
from hub.application.projects.result import ProjectDetails
from shared.mediator import query_handler


@query_handler(ListProjectsQuery)
class ReadProjectsHandler:
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProjectsQuery) -> tuple[ProjectDetails, ...]:
        assert query.actor_id is not None
        if query.actor_id is None:
            raise TypeError("ListProjectsQuery must be dispatched with an authenticated actor")
        return await self.repository.list_projects(query.actor_id)
