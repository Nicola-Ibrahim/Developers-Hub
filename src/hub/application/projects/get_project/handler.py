from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.get_project.query import ReadProject
from hub.application.projects.result import ProjectDetails
from hub.application.shared.errors import resource_not_found
from shared.mediator import QueryHandler


class ReadProjectHandler(QueryHandler[ReadProject]):
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, query: ReadProject) -> ProjectDetails:
        if query.project_id != query.access.project_id:
            raise resource_not_found()
        project = await self.repository.find_project(query.project_id)
        if project is None:
            raise resource_not_found()
        return project
