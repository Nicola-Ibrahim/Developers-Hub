"""One-time password setup credential lifecycle."""

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from identity.domain.aggregates.user import User
from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class PasswordSetup:
    id: UUID
    user_id: UUID
    issued_at: datetime
    expires_at: datetime
    consumed_at: datetime | None

    def __post_init__(self) -> None:
        timestamps = (self.issued_at, self.expires_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise IdentityValidationError("Password setup timestamps must be timezone-aware")
        if self.expires_at <= self.issued_at or (
            self.consumed_at is not None
            and (
                self.consumed_at.tzinfo is None
                or self.consumed_at.utcoffset() is None
                or self.consumed_at < self.issued_at
                or self.consumed_at >= self.expires_at
            )
        ):
            raise IdentityValidationError("Password setup lifecycle is invalid")

    @classmethod
    def issue(
        cls, setup_id: UUID, user: User, *, issued_at: datetime, expires_at: datetime
    ) -> "PasswordSetup":
        if not user.is_active:
            raise IdentityValidationError("An inactive user cannot receive password setup")
        return cls(setup_id, user.id, issued_at, expires_at, None)

    def consume(self, *, now: datetime, user: User) -> "PasswordSetup | None":
        if (
            user.id != self.user_id
            or not user.is_active
            or self.consumed_at is not None
            or now.tzinfo is None
            or now.utcoffset() is None
            or now < self.issued_at
            or self.expires_at <= now
        ):
            return None
        return replace(self, consumed_at=now)
