"""Password change validation and hashing policy."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

from identity.application.accounts.change_password.command import ChangePasswordCommand
from identity.application.interfaces.security import PasswordHasher
from identity.application.shared.results import PasswordChanged
from identity.domain.aggregates.user import User
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.records import AccountCredentials
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.domain.value_objects.credential_version import CredentialVersion
from identity.domain.value_objects.password import Password
from identity.domain.value_objects.user_name import UserName
from shared.mediator import command_handler


@dataclass(frozen=True)
class PreparedPasswordChange:
    user: User
    expected_version: int
    encoded_password: str = field(repr=False)


async def verify_password_change(
    passwords: PasswordHasher,
    account: AccountCredentials | None,
    command: ChangePasswordCommand,
) -> PreparedPasswordChange:
    if account is None or not await asyncio.to_thread(
        passwords.verify,
        command.current_password,
        account.password_hash,
    ):
        raise SessionAuthenticationRejected()
    password = Password(command.new_password)
    user = User(
        account.user_id,
        UserName(account.user_name),
        CredentialVersion(account.credential_version),
        account.active,
    )
    updated_user = user.change_credentials(password)
    return PreparedPasswordChange(
        updated_user,
        account.credential_version,
        await asyncio.to_thread(passwords.hash, password.value),
    )


@command_handler(ChangePasswordCommand)
class ChangePasswordHandler:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        passwords: PasswordHasher,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.passwords = passwords

    async def execute(self, command: ChangePasswordCommand) -> PasswordChanged:
        assert command.actor_id is not None
        assert command.actor_name is not None
        account = await self.load_account(command)
        if account is None or account.user_id != command.actor_id:
            raise SessionAuthenticationRejected()
        prepared = await verify_password_change(self.passwords, account, command)
        return await self.persist_password_change(command, prepared)

    async def load_account(self, command: ChangePasswordCommand) -> AccountCredentials | None:
        assert command.actor_name is not None
        return await self.users.find_login_account(command.actor_name)

    async def prepare_password_change(
        self, command: ChangePasswordCommand, account: AccountCredentials | None
    ) -> PreparedPasswordChange:
        assert command.actor_id is not None
        if account is None or account.user_id != command.actor_id:
            raise SessionAuthenticationRejected()
        return await verify_password_change(self.passwords, account, command)

    async def persist_password_change(
        self, command: ChangePasswordCommand, prepared: PreparedPasswordChange
    ) -> PasswordChanged:
        assert command.actor_id is not None
        now = datetime.now(UTC)
        if not await self.users.change_password(
            account=prepared.user,
            expected_version=prepared.expected_version,
            password_hash=prepared.encoded_password,
            now=now,
        ):
            raise SessionAuthenticationRejected()
        await self.sessions.revoke_user_sessions(command.actor_id, now)
        return PasswordChanged(command.actor_id)
