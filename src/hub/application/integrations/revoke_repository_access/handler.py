from hub.application.integrations.revoke_repository_access.command import (
    RevokeRepositoryAccessCommand,
)
from hub.application.integrations.revoke_repository_access.result import RepositoryAccessRevoked
from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import command_handler


@command_handler(RevokeRepositoryAccessCommand)
class RevokeRepositoryAccessHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: RevokeRepositoryAccessCommand) -> RepositoryAccessRevoked:
        assert command.project_id is not None
        await self.repository.revoke_repository_access(
            project_id=command.project_id,
            repository_id=command.repository_id,
            user_id=command.user_id,
        )
        return RepositoryAccessRevoked(
            project_id=command.project_id,
            repository_id=command.repository_id,
            user_id=command.user_id,
        )
