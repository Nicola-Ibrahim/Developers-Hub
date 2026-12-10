"""Register an approved project and its environments."""

from typing import ClassVar
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.project_directory import ProjectDirectory
from hub.application.interfaces.projects import ProjectProjection, ProjectRepository
from hub.application.interfaces.resources import ResourceRepository
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.domain.resources.capacity import ProjectQuotaConfiguration
from shared.mediator import AuthorizationMetadata, Command, command_handler


class CreateProjectResult(ProjectProjection):
    pass


class CreateProjectCommand(BaseModel, Command[CreateProjectResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.create", resource="project", mode="internal"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str
    owning_team: str
    environments: tuple[str, ...]


@command_handler(CreateProjectCommand)
class CreateProjectHandler:
    def __init__(
        self,
        directory: ProjectDirectory,
        repository: ProjectRepository,
        resources: ResourceRepository,
        quota_policy: ProjectQuotaConfiguration,
    ) -> None:
        self.directory, self.repository, self.resources = directory, repository, resources
        self.quota_policy = quota_policy

    async def execute(self, command: CreateProjectCommand) -> CreateProjectResult:
        try:
            name = ProjectName(command.name)
            team_name = TeamName(command.owning_team)
            environment_names = Project.validate_environment_names(command.environments)
        except DomainError as error:
            raise HubApplicationError(
                "invalid_registration", "Invalid project registration", kind="invalid"
            ) from error

        refs = await self.directory.register_references(name.value, team_name.value)
        project = Project.register(
            project_id=refs.project_id,
            name=name,
            owning_team_id=refs.team_id,
            owning_team_name=team_name,
            environment_names=environment_names,
            environment_ids=tuple(uuid4() for _ in command.environments),
        )
        current = await self.repository.get(project.id)
        if current is None:
            await self.repository.add(project)
        else:
            configured = current.configure(project)
            if not current.has_same_configuration(configured):
                if not await self.repository.save(configured):
                    raise HubApplicationError(
                        "project_registration_failed",
                        "Project could not be updated",
                        kind="conflict",
                    )
        await self.resources.initialize_project_quota(
            project.id, self.quota_policy.default_capacity
        )
        details = await self.repository.get_project(project.id)
        if details is None:
            raise HubApplicationError(
                "project_registration_failed", "Project could not be loaded", kind="internal"
            )
        return CreateProjectResult.model_validate(details.model_dump())
