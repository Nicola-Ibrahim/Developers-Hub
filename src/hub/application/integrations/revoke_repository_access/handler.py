from hub.application.integrations.revoke_repository_access.command import RevokeRepositoryAccess
from hub.application.interfaces.integrations import IntegrationRepository
from shared.mediator import CommandHandler


class RevokeRepositoryAccessHandler(CommandHandler[RevokeRepositoryAccess]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: RevokeRepositoryAccess) -> None:
        assert command.project_id is not None
        await self.repository.revoke_repository_access(
            project_id=command.project_id,
            repository_id=command.repository_id,
            user_id=command.user_id,
        )
