"""One-time password setup credential lifecycle."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PasswordSetup:
    user_id: UUID
    expires_at: datetime
    consumed_at: datetime | None

    def consume(self, *, now: datetime, user_is_active: bool) -> "PasswordSetup | None":
        if not user_is_active or self.consumed_at is not None or self.expires_at <= now:
            return None
        return PasswordSetup(self.user_id, self.expires_at, now)
