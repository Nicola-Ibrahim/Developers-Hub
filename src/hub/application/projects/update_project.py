from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.projects import ProjectRepository
from hub.application.shared.errors import resource_not_found
from hub.domain.projects.project import ProjectName
from shared.mediator import AuthorizationMetadata, Command, command_handler


class EnvironmentResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    name: str
    maximum_lifetime_seconds: int


class UpdateProjectResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    name: str
    owning_team_id: UUID | None
    owning_team_name: str | None
    configured: bool
    environments: tuple[EnvironmentResult, ...]


class UpdateProjectCommand(BaseModel, Command[UpdateProjectResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.update", resource="project"
    )

    project_id: UUID
    name: str = Field(min_length=1, max_length=100)


@command_handler(UpdateProjectCommand)
class UpdateProjectHandler:
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, command: UpdateProjectCommand) -> UpdateProjectResult:
        current = await self.repository.get(command.project_id)
        if current is None:
            raise resource_not_found()
        project = current.rename(ProjectName(command.name))
        if not await self.repository.save(project):
            raise resource_not_found()
        return UpdateProjectResult(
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
