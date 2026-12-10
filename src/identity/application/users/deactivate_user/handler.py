from datetime import UTC, datetime

from identity.application.users.deactivate_user.command import DeactivateUserCommand
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from shared.mediator import command_handler


@command_handler(DeactivateUserCommand)
class DeactivateUserHandler:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        project_access: IdentityProjectAccess,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.project_access = project_access

    async def execute(self, command: DeactivateUserCommand) -> None:
        if not await self.project_access.allow_user_deactivation(command.user_id):
            raise IdentityValidationError(
                "A project must retain an active administrator; retry if membership changed"
            )
        user = await self.users.get_for_update(command.user_id)
        if user is None:
            raise IdentityValidationError("User does not exist")
        deactivated = user.deactivate()
        if deactivated == user:
            return None

        now = datetime.now(UTC)
        await self.users.save(deactivated)
        await self.project_access.demote_user_admin_memberships(user.id)
        await self.sessions.revoke_all(user.id, now)
        await self.users.invalidate_password_setups(user.id, now)
