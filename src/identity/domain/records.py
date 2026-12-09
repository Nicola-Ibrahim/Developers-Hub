"""Pure snapshots exchanged between identity use cases and their storage port."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from identity.domain.aggregates.login_throttle import LoginThrottle


@dataclass(frozen=True)
class ApiTokenStatus:
    token_id: UUID
    user_id: UUID
    project_id: UUID
    revoked_at: datetime | None


@dataclass(frozen=True)
class PersonalApiToken:
    token_id: UUID
    name: str
    project_id: UUID
    scopes: tuple[str, ...]
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime

    def can_rotate(self, *, now: datetime, allowed_scopes: tuple[str, ...]) -> bool:
        return (
            self.revoked_at is None
            and self.expires_at > now
            and set(self.scopes) <= set(allowed_scopes)
        )

    def rotate(
        self,
        *,
        token_id: UUID,
        now: datetime,
        allowed_scopes: tuple[str, ...],
    ) -> tuple["PersonalApiToken", "PersonalApiToken"] | None:
        if not self.can_rotate(now=now, allowed_scopes=allowed_scopes):
            return None
        revoked = PersonalApiToken(
            self.token_id,
            self.name,
            self.project_id,
            self.scopes,
            self.expires_at,
            now,
            self.created_at,
        )
        replacement = PersonalApiToken(
            token_id,
            self.name,
            self.project_id,
            self.scopes,
            self.expires_at,
            None,
            now,
        )
        return revoked, replacement


@dataclass(frozen=True)
class PasswordSetup:
    user_id: UUID
    expires_at: datetime
    consumed_at: datetime | None

    def can_be_consumed(self, *, now: datetime, user_active: bool) -> bool:
        return user_active and self.consumed_at is None and self.expires_at > now

    def consume(self, *, now: datetime, user_active: bool) -> "PasswordSetup | None":
        if not self.can_be_consumed(now=now, user_active=user_active):
            return None
        return PasswordSetup(self.user_id, self.expires_at, now)


@dataclass(frozen=True)
class MembershipDetails:
    project_id: UUID
    project_name: str
    role: str


@dataclass(frozen=True)
class AccountCredentials:
    user_id: UUID
    user_name: str
    password_hash: str = field(repr=False)
    credential_version: int
    active: bool


@dataclass(frozen=True)
class LoginAttemptState:
    user_id: UUID | None
    user_name: str
    password_hash: str | None = field(repr=False)
    credential_version: int | None
    active: bool
    throttle: LoginThrottle


@dataclass(frozen=True)
class AccountSessionDetails:
    user_id: UUID
    user_name: str
    active: bool
    credential_version: int


@dataclass(frozen=True)
class AccountProfile:
    user_id: UUID
    user_name: str
    display_name: str | None


@dataclass(frozen=True)
class SessionPrincipal:
    user_id: UUID
    user_name: str
    session_id: UUID
    project_id: UUID | None
    project_name: str | None
    role: str | None
    scopes: tuple[str, ...]
    memberships: tuple[MembershipDetails, ...]
    csrf_token: str = field(repr=False)


@dataclass(frozen=True)
class ProjectMemberDetails:
    user_id: UUID
    user_name: str
    role: str
    active: bool
