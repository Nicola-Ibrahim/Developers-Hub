from datetime import UTC, datetime, timedelta
from uuid import uuid4

from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.users.start_password_setup.command import StartPasswordSetupCommand
from identity.application.users.start_password_setup.result import PasswordSetupStarted
from identity.domain.aggregates.password_setup import PasswordSetup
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
        setup = PasswordSetup.issue(
            uuid4(),
            user,
            issued_at=now,
            expires_at=now + timedelta(hours=1),
        )
        await self.users.add_password_setup(
            setup=setup,
            digest=self.hasher.digest(secret),
        )
        return PasswordSetupStarted(command.user_id, secret)
