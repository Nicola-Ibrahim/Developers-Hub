from hub.application.integrations.grant_repository_access.command import (
    GrantRepositoryAccessCommand,
)
from hub.application.interfaces.integrations import IntegrationRepository
from hub.application.shared.errors import PlatformRequestError
from hub.domain.integrations.repository_access import RepositoryAccess
from hub.domain.integrations.repository_role import RepositoryRole
from shared.mediator import command_handler


@command_handler(GrantRepositoryAccessCommand)
class GrantRepositoryAccessHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: GrantRepositoryAccessCommand) -> RepositoryAccess:
        assert command.project_id is not None
        role = RepositoryRole.parse(command.role)
        access = RepositoryAccess(command.repository_id, command.user_id, role)
        if not await self.repository.project_member_exists(
            project_id=command.project_id,
            user_id=command.user_id,
        ):
            raise PlatformRequestError(
                "project_member_required",
                "Repository access can only be granted to a project member",
                409,
            )
        await self.repository.grant_repository_access(
            project_id=command.project_id,
            access=access,
        )
        return access
