from hub.application.integrations.disconnect_repository.command import DisconnectRepositoryCommand
from hub.application.integrations.disconnect_repository.result import RepositoryDisconnected
from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import CommandHandler


class DisconnectRepositoryHandler(CommandHandler[DisconnectRepositoryCommand]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: DisconnectRepositoryCommand) -> RepositoryDisconnected:
        assert command.project_id is not None
        await self.repository.disconnect_repository(
            project_id=command.project_id, repository_id=command.repository_id
        )
        return RepositoryDisconnected(command.project_id, command.repository_id)
