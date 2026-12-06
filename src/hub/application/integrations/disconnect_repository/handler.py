from hub.application.integrations.disconnect_repository.command import DisconnectRepository
from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import CommandHandler


class DisconnectRepositoryHandler(CommandHandler[DisconnectRepository]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: DisconnectRepository) -> None:
        await self.repository.disconnect_repository(
            project_id=command.access.project_id, repository_id=command.repository_id
        )
