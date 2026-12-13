from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository
from hub.application.shared.errors import HubApplicationError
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
        integration = await self.repository.get_provider_integration(
            project_id=command.project_id, connector_id=command.connector_id
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        repositories = await self.repository.list_repositories_for_connector(
            project_id=integration.project_id,
            connector_id=integration.id,
        )
        for repository in repositories:
            disconnected_repository = repository.disconnect()
            if not await self.repository.save_repository(disconnected_repository):
                raise HubApplicationError(
                    "repository_not_found",
                    "Connected repository was not found",
                    kind="not_found",
                )
            await self.repository.revoke_all_repository_access(
                project_id=disconnected_repository.project_id,
                repository_id=disconnected_repository.id,
            )
        disconnected = integration.disconnect()
        if integration.connected and not await self.repository.disconnect_provider(disconnected):
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        return ProviderDisconnected(
            project_id=disconnected.project_id, connector_id=disconnected.id
        )
