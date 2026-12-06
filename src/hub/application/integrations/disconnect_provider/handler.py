from hub.application.integrations.disconnect_provider.command import DisconnectProvider
from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import CommandHandler


class DisconnectProviderHandler(CommandHandler[DisconnectProvider]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: DisconnectProvider) -> None:
        assert command.project_id is not None
        await self.repository.disconnect_provider(
            project_id=command.project_id, connector_id=command.connector_id
        )
