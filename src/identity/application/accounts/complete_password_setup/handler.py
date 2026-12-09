import asyncio
from datetime import UTC, datetime

from identity.application.accounts.complete_password_setup.command import (
    CompletePasswordSetupCommand,
)
from identity.application.interfaces.security import PasswordHasher, TokenHasher
from identity.application.shared.results import PasswordSetupCompleted
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.value_objects.password import Password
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

    async def execute(self, command: CompletePasswordSetupCommand) -> PasswordSetupCompleted:
        encoded = await self.prepare(command)
        return await self.persist(command, encoded)

    async def prepare(self, command: CompletePasswordSetupCommand) -> tuple[Password, str]:
        password = Password(command.new_password)
        encoded = await asyncio.to_thread(self.passwords.hash, password.value)
        return password, encoded

    async def persist(
        self, command: CompletePasswordSetupCommand, prepared: tuple[Password, str]
    ) -> PasswordSetupCompleted:
        password, encoded = prepared
        now = datetime.now(UTC)
        user_id = await self.users.consume_password_setup(
            digest=self.hasher.digest(command.secret),
            password=password,
            password_hash=encoded,
            now=now,
        )
        if user_id is None:
            return PasswordSetupCompleted(None)
        await self.sessions.revoke_user_sessions(user_id, now)
        return PasswordSetupCompleted(user_id)
