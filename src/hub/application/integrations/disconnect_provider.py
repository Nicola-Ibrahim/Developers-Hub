from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import AuthorizationMetadata, Command, command_handler


class ProviderDisconnected(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    connector_id: UUID


class DisconnectProviderCommand(BaseModel, Command[ProviderDisconnected]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.provider.disconnect", resource="repository"
    )

    project_id: UUID
    connector_id: UUID


@command_handler(DisconnectProviderCommand)
class DisconnectProviderHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: DisconnectProviderCommand) -> ProviderDisconnected:
        await self.repository.disconnect_provider(
            project_id=command.project_id, connector_id=command.connector_id
        )
        return ProviderDisconnected(
            project_id=command.project_id, connector_id=command.connector_id
        )
