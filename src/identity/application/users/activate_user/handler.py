from datetime import UTC, datetime

from identity.application.users.activate_user.command import ActivateUserCommand
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.user_repository import UserRepository
from shared.mediator import command_handler


@command_handler(ActivateUserCommand)
class ActivateUserHandler:
    def __init__(self, users: UserRepository) -> None:
        self.users = users

    async def execute(self, command: ActivateUserCommand) -> None:
        user = await self.users.get_for_update(command.user_id)
        if user is None:
            raise IdentityValidationError("User does not exist")
        activated = user.activate()
        if activated == user:
            return None
        await self.users.save(activated)
        await self.users.invalidate_password_setups(user.id, datetime.now(UTC))
