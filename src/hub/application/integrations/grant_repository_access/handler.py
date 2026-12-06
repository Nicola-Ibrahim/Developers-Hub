from hub.application.integrations.grant_repository_access.command import GrantRepositoryAccess
from hub.application.interfaces.integrations import IntegrationRepository
from hub.domain.integrations.repository_access import RepositoryAccess
from hub.domain.integrations.repository_role import RepositoryRole
from shared.mediator import CommandHandler


class GrantRepositoryAccessHandler(CommandHandler[GrantRepositoryAccess]):
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: GrantRepositoryAccess) -> None:
        assert command.project_id is not None
        role = RepositoryRole.parse(command.role)
        await self.repository.grant_repository_access(
            project_id=command.project_id,
            access=RepositoryAccess(command.repository_id, command.user_id, role),
        )
