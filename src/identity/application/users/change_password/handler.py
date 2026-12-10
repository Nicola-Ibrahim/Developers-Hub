"""Password change validation, hashing, and atomic security-version update."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

from identity.application.interfaces.security import PasswordHasher
from identity.application.users.change_password.command import ChangePasswordCommand
from identity.contracts import AuthenticatedPrincipal
from identity.domain.aggregates.user import User
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserCredentials, UserRepository
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.domain.value_objects.password import Password
from shared.mediator import command_handler


@dataclass(frozen=True, slots=True)
class PreparedPasswordChange:
    user: User
    expected_version: int
    encoded_password: str = field(repr=False)


async def verify_password_change(
    passwords: PasswordHasher,
    credentials: UserCredentials | None,
    command: ChangePasswordCommand,
) -> PreparedPasswordChange:
    if credentials is None or not await asyncio.to_thread(
        passwords.verify, command.current_password, credentials.password_hash
    ):
        raise SessionAuthenticationRejected()
    password = Password(command.new_password)
    updated_user = credentials.user.change_password()
    encoded = await asyncio.to_thread(passwords.hash, password.value)
    return PreparedPasswordChange(updated_user, credentials.user.security_version, encoded)


@command_handler(ChangePasswordCommand)
class ChangePasswordHandler:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        passwords: PasswordHasher,
        principal: AuthenticatedPrincipal,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.passwords = passwords
        self.principal = principal

    async def execute(self, command: ChangePasswordCommand) -> None:
        credentials = await self.load_credentials()
        prepared = await self.prepare_password_change(command, credentials)
        await self.persist_password_change(command, prepared)

    async def load_credentials(self) -> UserCredentials | None:
        return await self.users.get_credentials_by_user_id(self.principal.user_id)

    async def prepare_password_change(
        self, command: ChangePasswordCommand, credentials: UserCredentials | None
    ) -> PreparedPasswordChange:
        if credentials is None or credentials.user.id != self.principal.user_id:
            raise SessionAuthenticationRejected()
        return await verify_password_change(self.passwords, credentials, command)

    async def persist_password_change(
        self, _command: ChangePasswordCommand, prepared: PreparedPasswordChange
    ) -> None:
        if not await self.users.save_credentials(
            user=prepared.user,
            expected_version=prepared.expected_version,
            password_hash=prepared.encoded_password,
        ):
            raise SessionAuthenticationRejected()
        now = datetime.now(UTC)
        await self.sessions.revoke_all(self.principal.user_id, now)
        await self.users.invalidate_password_setups(self.principal.user_id, now)
