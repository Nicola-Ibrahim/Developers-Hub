from datetime import UTC, datetime, timedelta

from identity.application.accounts.start_password_setup.command import StartPasswordSetupCommand
from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.shared.results import PasswordSetupStarted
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

        await self.users.issue_password_setup(
            user_id=command.user_id,
            digest=self.hasher.digest(secret),
            expires_at=now + timedelta(hours=1),
            actor_id=command.actor_id,
            now=now,
        )
        return PasswordSetupStarted(command.user_id, secret)
