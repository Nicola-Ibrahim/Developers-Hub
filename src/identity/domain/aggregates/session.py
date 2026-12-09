"""Session entity without raw session or CSRF secrets."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from identity.domain.errors import IdentityValidationError
from identity.domain.value_objects.session_expiry import SessionExpiry

_ACTIVITY_TOUCH_INTERVAL = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class Session:
    id: UUID
    user_id: UUID
    created_at: datetime
    last_seen_at: datetime
    expiry: SessionExpiry
    revoked_at: datetime | None
    credential_version: int
    selected_project_id: UUID | None = None

    def __post_init__(self) -> None:
        timestamps = (self.created_at, self.last_seen_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise IdentityValidationError("Session timestamps must be timezone-aware")
        if self.revoked_at is not None and (
            self.revoked_at.tzinfo is None or self.revoked_at.utcoffset() is None
        ):
            raise IdentityValidationError("Session revocation time must be timezone-aware")
        if self.last_seen_at < self.created_at or self.credential_version < 1:
            raise IdentityValidationError("Session state is invalid")

    def revoke(self, at: datetime) -> "Session":
        """Return the revoked session, preserving the first revocation time."""
        if at.tzinfo is None or at.utcoffset() is None:
            raise IdentityValidationError("Session revocation time must be timezone-aware")
        if self.revoked_at is not None:
            return self
        return replace(self, revoked_at=at)

    def touch(self, at: datetime) -> "Session":
        if at.tzinfo is None or at.utcoffset() is None:
            raise IdentityValidationError("Session touch time must be timezone-aware")
        if at - self.last_seen_at < _ACTIVITY_TOUCH_INTERVAL:
            return self
        return replace(
            self,
            last_seen_at=at,
            expiry=self.expiry.renew_idle(at),
        )

    def select_project(self, project_id: UUID, at: datetime) -> "Session":
        if at.tzinfo is None or at.utcoffset() is None:
            raise IdentityValidationError("Session touch time must be timezone-aware")
        return replace(
            self,
            selected_project_id=project_id,
            last_seen_at=at,
            expiry=self.expiry.renew_idle(at),
        )

    def accepts(self, *, now: datetime, user_active: bool, credential_version: int) -> bool:
        return (
            user_active
            and self.revoked_at is None
            and self.credential_version == credential_version
            and now < self.expiry.idle_at
            and now < self.expiry.absolute_at
        )
