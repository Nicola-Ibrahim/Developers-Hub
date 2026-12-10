from datetime import UTC, datetime, timedelta

from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.users.start_password_setup.command import StartPasswordSetupCommand
from identity.application.users.start_password_setup.result import PasswordSetupStarted
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.user_repository import UserRepository
from shared.mediator import command_handler


@command_handler(StartPasswordSetupCommand)
class StartPasswordSetupHandler:
    def __init__(
        self,
        users: UserRepository,
        generator: TokenGenerator,
        hasher: TokenHasher,
    ) -> None:
        self.users = users
        self.generator = generator
        self.hasher = hasher

    async def execute(self, command: StartPasswordSetupCommand) -> PasswordSetupStarted:
        secret, now = self.generator.generate(), datetime.now(UTC)
        user = await self.users.get_for_update(command.user_id)
        if user is None:
            raise IdentityValidationError("User does not exist or is disabled")
        user.require_password_setup_eligibility()

        await self.users.issue_password_setup(
            user=user,
            digest=self.hasher.digest(secret),
            expires_at=now + timedelta(hours=1),
            now=now,
        )
        return PasswordSetupStarted(command.user_id, secret)
