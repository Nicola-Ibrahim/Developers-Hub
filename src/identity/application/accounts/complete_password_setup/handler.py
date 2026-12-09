import asyncio
from datetime import UTC, datetime

from identity.application.accounts.complete_password_setup.command import (
    CompletePasswordSetupCommand,
)
from identity.application.interfaces.security import PasswordHasher, TokenHasher
from identity.application.shared.results import PasswordSetupCompleted
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.records import PasswordSetup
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
        digest = self.hasher.digest(command.secret)
        loaded = await self.users.load_password_setup_for_update(digest)
        if loaded is None:
            return PasswordSetupCompleted(None)
        user, setup = loaded
        consumed_setup: PasswordSetup | None = setup.consume(now=now, user_active=user.active)
        if consumed_setup is None:
            return PasswordSetupCompleted(None)
        updated_user = user.change_credentials(password)
        user_id = user.id
        await self.users.save_password_setup(
            digest=digest,
            setup=consumed_setup,
            user=updated_user,
            password_hash=encoded,
            now=now,
        )
        await self.sessions.revoke_user_sessions(user_id, now)
        return PasswordSetupCompleted(user_id)
