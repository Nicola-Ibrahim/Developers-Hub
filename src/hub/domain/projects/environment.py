"""Validated project environment identity."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from hub.domain.errors import DomainError

_NAME = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
DEFAULT_ENVIRONMENT_LIFETIME_SECONDS = 86_400
MAX_ENVIRONMENT_LIFETIME_SECONDS = 2_592_000


@dataclass(frozen=True, slots=True)
class EnvironmentName:
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _NAME.fullmatch(self.value):
            raise DomainError("Environment name is invalid.")


@dataclass(frozen=True, slots=True)
class Environment:
    id: UUID
    project_id: UUID
    name: EnvironmentName
    maximum_lifetime_seconds: int = DEFAULT_ENVIRONMENT_LIFETIME_SECONDS

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or not isinstance(self.project_id, UUID):
            raise DomainError("Environment identities must be UUIDs.")
        if not isinstance(self.name, EnvironmentName):
            raise DomainError("Environment name is invalid.")
        if (
            isinstance(self.maximum_lifetime_seconds, bool)
            or not isinstance(self.maximum_lifetime_seconds, int)
            or not 1 <= self.maximum_lifetime_seconds <= MAX_ENVIRONMENT_LIFETIME_SECONDS
        ):
            raise DomainError("Environment maximum lifetime must be between 1 second and 30 days.")

    def maximum_expiry(self, now: datetime) -> datetime:
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise DomainError("Environment lifetime calculation requires a timezone-aware time.")
        return now + timedelta(seconds=self.maximum_lifetime_seconds)

    def set_maximum_lifetime(self, seconds: int) -> "Environment":
        return Environment(self.id, self.project_id, self.name, seconds)
