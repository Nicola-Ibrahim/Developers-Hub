from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.list_projects.query import ListProjects
from hub.application.projects.result import ProjectDetails
from hub.application.shared.errors import resource_not_found
from shared.mediator import QueryHandler


class ReadProjectsHandler(QueryHandler[ListProjects]):
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProjects) -> tuple[ProjectDetails, ...]:
        results = []
        for access in query.accesses:
            project = await self.repository.get_project(access.project_id)
            if project is None:
                raise resource_not_found()
            results.append(project)
        return tuple(results)
