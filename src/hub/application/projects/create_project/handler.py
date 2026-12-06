"""Register an approved project and its environments."""

from hub.application.interfaces.projects import ProjectRepository
from hub.application.interfaces.resources import ResourceRepository
from hub.application.projects.result import ProjectDetails
from hub.domain.projects.project import Project
from hub.domain.resource_management.capacity import Capacity


class CreateProjectHandler:
    def __init__(self, repository: ProjectRepository, resources: ResourceRepository) -> None:
        self.repository, self.resources = repository, resources

    async def execute(self, project: Project) -> ProjectDetails:
        current = await self.repository.get(project.id)
        if current is None:
            await self.repository.add(project)
        else:
            configured = current.configure(project)
            if not current.has_same_configuration(configured):
                await self.repository.save(configured)
        await self.resources.initialize_project_quota(
            project.id, Capacity(3, 2000, 2147483648, 5368709120)
        )
        details = await self.repository.get_project(project.id)
        if details is None:
            raise RuntimeError("Persisted project could not be loaded")
        return details
