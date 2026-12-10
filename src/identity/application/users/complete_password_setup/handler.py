import asyncio
from datetime import UTC, datetime

from identity.application.interfaces.security import PasswordHasher, TokenHasher
from identity.application.interfaces.sessions import SessionRepository
from identity.application.interfaces.users import UserRepository
from identity.application.users.complete_password_setup.command import (
    CompletePasswordSetupCommand,
)
from identity.domain.authentication.password_setup import PasswordSetup
from identity.domain.errors import IdentityValidationError
from identity.domain.user.password import NewPassword
from shared.mediator import command_handler


@command_handler(CompletePasswordSetupCommand)
class CompletePasswordSetupHandler:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        passwords: PasswordHasher,
        hasher: TokenHasher,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.passwords = passwords
        self.hasher = hasher

    async def execute(self, command: CompletePasswordSetupCommand) -> None:
        encoded = await self.prepare(command)
        return await self.persist(command, encoded)

    async def prepare(self, command: CompletePasswordSetupCommand) -> str:
        password = NewPassword(command.new_password)
        return await asyncio.to_thread(self.passwords.hash, password.value)

    async def persist(self, command: CompletePasswordSetupCommand, encoded: str) -> None:
        now = datetime.now(UTC)
        digest = self.hasher.digest(command.secret)
        loaded = await self.users.load_password_setup_for_update(digest)
        if loaded is None:
            raise IdentityValidationError("Password setup credential is invalid or expired")
        user, setup = loaded
        consumed_setup: PasswordSetup | None = setup.consume(now=now, user=user)
        if consumed_setup is None:
            raise IdentityValidationError("Password setup credential is invalid or expired")
        updated_user = user.credentials_changed()
        await self.users.consume_password_setup(
            setup=consumed_setup,
            user=updated_user,
            password_hash=encoded,
        )
        await self.sessions.revoke_all(user.id, now)
