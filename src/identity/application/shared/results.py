"""Typed outcomes returned by Identity command handlers."""

from dataclasses import dataclass, field
from uuid import UUID

from identity.domain.records import PersonalApiToken


@dataclass(frozen=True, slots=True)
class UserCreated:
    user_id: UUID
    user_name: str


@dataclass(frozen=True, slots=True)
class UserStatusChanged:
    user_id: UUID
    active: bool
    changed: bool


@dataclass(frozen=True, slots=True)
class PasswordSetupStarted:
    user_id: UUID
    secret: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class PasswordSetupCompleted:
    user_id: UUID | None

    @property
    def completed(self) -> bool:
        return self.user_id is not None


@dataclass(frozen=True, slots=True)
class PasswordChanged:
    user_id: UUID


@dataclass(frozen=True, slots=True)
class ApiTokenRevocation:
    token_id: UUID
    revoked: bool


@dataclass(frozen=True, slots=True)
class PersonalTokenRevocation:
    token_id: UUID
    revoked: bool


@dataclass(frozen=True, slots=True)
class PersonalTokenIssued:
    token: PersonalApiToken
    secret: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class PersonalTokenRotation:
    token: PersonalApiToken | None
    secret: str | None = field(default=None, repr=False)

    @property
    def rotated(self) -> bool:
        return self.token is not None and self.secret is not None


@dataclass(frozen=True, slots=True)
class SessionLogout:
    session_id: UUID | None
    revoked: bool


@dataclass(frozen=True, slots=True)
class SessionsRevoked:
    actor_id: UUID
    count: int


@dataclass(frozen=True, slots=True)
class SessionRevocation:
    session_id: UUID
    revoked: bool
