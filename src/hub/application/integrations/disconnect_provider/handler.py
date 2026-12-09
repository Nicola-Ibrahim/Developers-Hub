from hub.application.integrations.disconnect_provider.command import DisconnectProviderCommand
from hub.application.integrations.disconnect_provider.result import ProviderDisconnected
from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import command_handler


@command_handler(DisconnectProviderCommand)
class DisconnectProviderHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: DisconnectProviderCommand) -> ProviderDisconnected:
        assert command.project_id is not None
        await self.repository.disconnect_provider(
            project_id=command.project_id, connector_id=command.connector_id
        )
        return ProviderDisconnected(command.project_id, command.connector_id)
