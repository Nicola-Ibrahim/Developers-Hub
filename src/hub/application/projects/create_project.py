"""Register an approved project and its environments."""

from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.projects import ProjectRepository
from hub.application.interfaces.resources import ResourceRepository
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.domain.resources.capacity import ProjectQuotaConfiguration
from shared.mediator import AuthorizationMetadata, Command, command_handler


class EnvironmentResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    name: str
    maximum_lifetime_seconds: int


class CreateProjectResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    name: str
    owning_team_id: UUID | None
    owning_team_name: str | None
    configured: bool
    environments: tuple[EnvironmentResult, ...]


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
        repository: ProjectRepository,
        resources: ResourceRepository,
        quota_policy: ProjectQuotaConfiguration,
    ) -> None:
        self.repository, self.resources = repository, resources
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

        await self.repository.lock_registration(name.value)
        current = await self.repository.get_by_name(name.value)
        if current is not None and current.configured:
            try:
                matches = current.matches_registration(
                    name=name,
                    owning_team_name=team_name,
                    environment_names=environment_names,
                )
            except DomainError as error:
                raise HubApplicationError(
                    "project_already_configured",
                    "Project is already configured with different settings",
                    kind="conflict",
                ) from error
            if not matches:
                raise HubApplicationError(
                    "project_already_configured",
                    "Project is already configured with different settings",
                    kind="conflict",
                )
            project = current
        else:
            team_id = await self.repository.ensure_team(team_name.value)
            project = Project.register(
                project_id=uuid4() if current is None else current.id,
                name=name,
                owning_team_id=team_id,
                owning_team_name=team_name,
                environment_names=environment_names,
                environment_ids=tuple(uuid4() for _ in environment_names),
            )
            if current is None:
                await self.repository.add(project)
            else:
                try:
                    project = current.configure(project)
                except DomainError as error:
                    raise HubApplicationError(
                        "project_already_configured",
                        "Project is already configured with different settings",
                        kind="conflict",
                    ) from error
                if not await self.repository.save(project):
                    raise HubApplicationError(
                        "project_registration_failed",
                        "Project could not be updated",
                        kind="conflict",
                    )
        await self.resources.initialize_project_quota(
            project.id, self.quota_policy.default_capacity
        )
        return CreateProjectResult(
            project_id=project.id,
            name=project.name.value,
            owning_team_id=project.owning_team_id,
            owning_team_name=(project.owning_team_name.value if project.owning_team_name else None),
            configured=project.configured,
            environments=tuple(
                EnvironmentResult(
                    id=environment.id,
                    name=environment.name.value,
                    maximum_lifetime_seconds=environment.maximum_lifetime_seconds,
                )
                for environment in project.environments
            ),
        )
