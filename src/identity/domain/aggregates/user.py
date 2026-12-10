"""Registered user identity, profile, and security lifecycle."""

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from identity.domain.errors import IdentityValidationError
from identity.domain.value_objects.display_name import DisplayName
from identity.domain.value_objects.username import Username


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    username: Username
    is_active: bool
    security_version: int
    display_name: DisplayName | None
    created_at: datetime

    def __post_init__(self) -> None:
        if (
            isinstance(self.security_version, bool)
            or not isinstance(self.security_version, int)
            or self.security_version < 1
        ):
            raise IdentityValidationError("Security version must be a positive integer")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise IdentityValidationError("User creation time must be timezone-aware")

    @classmethod
    def register(cls, user_id: UUID, username: Username, now: datetime) -> "User":
        return cls(user_id, username, True, 1, None, now)

    def activate(self) -> "User":
        if self.is_active:
            return self
        return replace(self, is_active=True, security_version=self.security_version + 1)

    def deactivate(self) -> "User":
        if not self.is_active:
            return self
        return replace(self, is_active=False, security_version=self.security_version + 1)

    def accepts_credentials(self, *, password_matches: bool) -> bool:
        return self.is_active and password_matches

    def change_password(self) -> "User":
        if not self.is_active:
            raise IdentityValidationError("A disabled user cannot change password")
        return replace(self, security_version=self.security_version + 1)

    def update_profile(self, display_name: str | None) -> "User":
        value = DisplayName(display_name) if display_name is not None else None
        return replace(self, display_name=value)

    def require_password_setup_eligibility(self) -> None:
        if not self.is_active:
            raise IdentityValidationError("User does not exist or is disabled")
