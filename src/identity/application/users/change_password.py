"""Password change validation, hashing, and atomic security-version update."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from identity.application.interfaces.security import PasswordHasher
from identity.application.interfaces.sessions import SessionRepository
from identity.application.interfaces.users import UserCredentials, UserRepository
from identity.contracts import AuthenticatedPrincipal
from identity.domain.errors import SessionAuthenticationRejected
from identity.domain.user.password import NewPassword
from identity.domain.user.user import User
from shared.mediator import AuthorizationMetadata, Command, command_handler


class ChangePasswordResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    completed: bool = True


class ChangePasswordCommand(BaseModel, Command[ChangePasswordResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="identity.password.change"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    current_password: str = Field(repr=False)
    new_password: str = Field(repr=False)


@dataclass(frozen=True, slots=True)
class PreparedPasswordChange:
    user: User
    expected_version: int
    encoded_password: str = field(repr=False)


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

    async def execute(self, command: ChangePasswordCommand) -> ChangePasswordResult:
        credentials = await self.load_credentials()
        prepared = await self.prepare_password_change(command, credentials)
        await self.persist_password_change(prepared)
        return ChangePasswordResult()

    async def load_credentials(self) -> UserCredentials | None:
        return await self.users.get_credentials_by_user_id(self.principal.user_id)

    async def prepare_password_change(
        self, command: ChangePasswordCommand, credentials: UserCredentials | None
    ) -> PreparedPasswordChange:
        if credentials is None or credentials.user.id != self.principal.user_id:
            raise SessionAuthenticationRejected()
        password_matches = await asyncio.to_thread(
            self.passwords.verify, command.current_password, credentials.password_hash
        )
        if not password_matches:
            raise SessionAuthenticationRejected()
        password = NewPassword(command.new_password)
        updated_user = credentials.user.credentials_changed()
        encoded = await asyncio.to_thread(self.passwords.hash, password.value)
        return PreparedPasswordChange(updated_user, credentials.user.security_version, encoded)

    async def persist_password_change(self, prepared: PreparedPasswordChange) -> None:
        if not await self.users.save_credentials(
            user=prepared.user,
            expected_version=prepared.expected_version,
            password_hash=prepared.encoded_password,
        ):
            raise SessionAuthenticationRejected()
        now = datetime.now(UTC)
        await self.sessions.revoke_all(self.principal.user_id, now)
        await self.users.invalidate_password_setups(self.principal.user_id, now)
