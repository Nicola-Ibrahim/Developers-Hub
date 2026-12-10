from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import AuthorizationMetadata, Command, command_handler


class RepositoryDisconnected(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    repository_id: UUID


class DisconnectRepositoryCommand(BaseModel, Command[RepositoryDisconnected]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repositories.disconnect", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@command_handler(DisconnectRepositoryCommand)
class DisconnectRepositoryHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: DisconnectRepositoryCommand) -> RepositoryDisconnected:
        await self.repository.disconnect_repository(
            project_id=command.project_id, repository_id=command.repository_id
        )
        return RepositoryDisconnected(
            project_id=command.project_id, repository_id=command.repository_id
        )
