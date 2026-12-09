"""Typed outcomes returned by Identity command handlers."""

from dataclasses import dataclass, field
from uuid import UUID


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


@dataclass(frozen=True, slots=True)
class CsrfTokenRotated:
    session_id: UUID
    csrf_token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class ActiveProjectSelected:
    session_id: UUID
    project_id: UUID
    csrf_token: str = field(repr=False)
