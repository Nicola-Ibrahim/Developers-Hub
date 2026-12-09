"""Register an approved project and its environments."""

from uuid import uuid4

from hub.application.interfaces.projects import ProjectRepository
from hub.application.interfaces.resources import ResourceRepository
from hub.application.projects.create_project.command import CreateProjectCommand
from hub.application.projects.result import ProjectDetails
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project
from hub.domain.projects.project_directory import ProjectDirectory
from hub.domain.projects.project_identifier import ProjectIdentifier
from hub.domain.resource_management.project_quota_policy import ProjectQuotaPolicy
from shared.mediator import command_handler


@command_handler(CreateProjectCommand)
class CreateProjectHandler:
    def __init__(
        self,
        directory: ProjectDirectory,
        repository: ProjectRepository,
        resources: ResourceRepository,
        quota_policy: ProjectQuotaPolicy,
    ) -> None:
        self.directory, self.repository, self.resources = directory, repository, resources
        self.quota_policy = quota_policy

    async def execute(self, command: CreateProjectCommand) -> ProjectDetails:
        try:
            name = ProjectIdentifier(command.name)
            team_name = ProjectIdentifier(command.owning_team)
            environment_names = tuple(EnvironmentName(value) for value in command.environments)
            Project.require_valid_environment_names(environment_names)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_registration", "Invalid project registration", 422
            ) from error

        refs = await self.directory.register_references(name.value, team_name.value)
        project = Project(
            id=refs.project_id,
            name=name,
            owning_team_id=refs.team_id,
            owning_team_name=team_name,
            environments=tuple(
                Environment(uuid4(), refs.project_id, environment_name)
                for environment_name in environment_names
            ),
            configured=True,
        )
        current = await self.repository.get(project.id)
        if current is None:
            await self.repository.add(project)
        else:
            configured = current.configure(project)
            if not current.has_same_configuration(configured):
                await self.repository.save(configured)
        await self.resources.initialize_project_quota(
            project.id, self.quota_policy.default_capacity
        )
        details = await self.repository.get_project(project.id)
        if details is None:
            raise PlatformRequestError(
                "project_registration_failed", "Project could not be loaded", 500
            )
        return details
