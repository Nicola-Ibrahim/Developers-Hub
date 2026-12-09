from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.result import ProjectDetails
from hub.application.projects.update_project.command import UpdateProjectCommand
from hub.application.shared.errors import resource_not_found
from hub.domain.projects.project_identifier import ProjectIdentifier
from shared.mediator import command_handler


@command_handler(UpdateProjectCommand)
class UpdateProjectHandler:
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, command: UpdateProjectCommand) -> ProjectDetails:
        assert command.project_id is not None
        if command.project_id != command.project_id:
            raise resource_not_found()
        current = await self.repository.get(command.project_id)
        if current is None:
            raise resource_not_found()
        project = current.rename(ProjectIdentifier(command.name))
        await self.repository.save(project)
        details = await self.repository.get_project(project.id)
        if details is None:
            raise resource_not_found()
        return details
