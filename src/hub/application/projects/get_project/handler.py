from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.get_project.query import GetProject
from hub.application.projects.result import ProjectDetails
from hub.application.shared.errors import resource_not_found
from shared.mediator import QueryHandler


class ReadProjectHandler(QueryHandler[GetProject]):
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetProject) -> ProjectDetails:
        assert query.project_id is not None
        project = await self.repository.get_project(query.project_id)
        if project is None:
            raise resource_not_found()
        return project
