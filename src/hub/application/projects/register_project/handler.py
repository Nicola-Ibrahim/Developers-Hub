"""Register an approved project and its environments."""

from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.result import ProjectDetails
from hub.domain.projects.project import Project


class RegisterProjectHandler:
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, project: Project) -> ProjectDetails:
        return await self.repository.register_project(project)
