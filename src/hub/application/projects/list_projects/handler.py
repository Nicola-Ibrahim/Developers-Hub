from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.list_projects.query import ListProjects
from hub.application.projects.result import ProjectDetails
from shared.mediator import QueryHandler


class ReadProjectsHandler(QueryHandler[ListProjects]):
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProjects) -> tuple[ProjectDetails, ...]:
        assert query.actor_id is not None
        if query.actor_id is None:
            raise TypeError("ListProjects must be dispatched with an authenticated actor")
        return await self.repository.list_projects(query.actor_id)
