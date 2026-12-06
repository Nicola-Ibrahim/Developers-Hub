from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.result import ProjectDetails
from hub.application.projects.update_project.command import UpdateProject
from hub.application.shared.errors import resource_not_found
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project
from hub.domain.projects.project_identifier import ProjectIdentifier
from shared.mediator import CommandHandler


class UpdateProjectHandler(CommandHandler[UpdateProject]):
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, command: UpdateProject) -> ProjectDetails:
        if command.project_id != command.access.project_id:
            raise resource_not_found()
        current = await self.repository.get_project(command.project_id)
        if current is None:
            raise resource_not_found()
        project = Project(
            id=current.project_id,
            name=ProjectIdentifier(command.name),
            owning_team_id=current.owning_team_id,
            owning_team_name=(
                ProjectIdentifier(current.owning_team_name)
                if current.owning_team_name is not None
                else None
            ),
            environments=tuple(
                Environment(item.id, current.project_id, EnvironmentName(item.name))
                for item in current.environments
            ),
            configured=current.configured,
        )
        return await self.repository.update_project(project)
