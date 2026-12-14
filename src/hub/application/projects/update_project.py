from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.projects import ProjectRepository
from hub.application.shared.errors import HubApplicationError, resource_not_found
from hub.domain.projects.project import ProjectName
from shared.mediator import AuthorizationMetadata, Command, command_handler


class EnvironmentResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    name: str
    lifetime: str = "ephemeral"
    maximum_lifetime_seconds: int | None


class UpdateProjectResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    organization_id: UUID
    name: str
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
        await self.repository.lock_registration(project.organization_id, project.name.value)
        conflicting = await self.repository.get_by_name(project.organization_id, project.name.value)
        if conflicting is not None and conflicting.id != project.id:
            raise HubApplicationError(
                "project_name_conflict",
                "Project name already exists in this organization",
                kind="conflict",
            )
        if not await self.repository.save(project):
            raise resource_not_found()
        return UpdateProjectResult(
            project_id=project.id,
            organization_id=project.organization_id,
            name=project.name.value,
            environments=tuple(
                EnvironmentResult(
                    id=environment.id,
                    name=environment.name.value,
                    lifetime=environment.lifetime.value,
                    maximum_lifetime_seconds=environment.maximum_lifetime_seconds,
                )
                for environment in project.environments
            ),
        )
