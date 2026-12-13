"""Update the lifetime policy for one project environment definition."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.projects import ProjectRepository
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError
from shared.mediator import AuthorizationMetadata, Command, command_handler


class EnvironmentPolicyUpdated(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    environment_id: UUID
    maximum_lifetime_seconds: int


class UpdateEnvironmentPolicyCommand(BaseModel, Command[EnvironmentPolicyUpdated]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.update", resource="project"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    environment_id: UUID
    maximum_lifetime_seconds: int = Field(ge=1, le=2_592_000)


@command_handler(UpdateEnvironmentPolicyCommand)
class UpdateEnvironmentPolicyHandler:
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, command: UpdateEnvironmentPolicyCommand) -> EnvironmentPolicyUpdated:
        project = await self.repository.get(command.project_id)
        if project is None:
            raise HubApplicationError("not_found", "Project not found", kind="not_found")
        try:
            updated = project.set_environment_maximum_lifetime(
                environment_id=command.environment_id,
                maximum_lifetime_seconds=command.maximum_lifetime_seconds,
            )
        except DomainError as error:
            raise HubApplicationError(
                "environment_not_found", "Environment not found in this project", kind="not_found"
            ) from error
        if updated is not project and not await self.repository.save(updated):
            raise HubApplicationError("not_found", "Project not found", kind="not_found")
        environment = next(
            item for item in updated.environments if item.id == command.environment_id
        )
        return EnvironmentPolicyUpdated(
            project_id=updated.id,
            environment_id=environment.id,
            maximum_lifetime_seconds=environment.maximum_lifetime_seconds,
        )
