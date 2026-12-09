"""Locked quota facts and resource admission policy."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.resource_management.capacity import Capacity


@dataclass(frozen=True, slots=True)
class ResourceAdmission:
    project_id: UUID
    environment_id: UUID
    target_id: str
    project_usage: Capacity
    project_limit: Capacity
    target_usage: Capacity
    target_limit: Capacity
    accepted_at: datetime

    def __post_init__(self) -> None:
        if self.accepted_at.tzinfo is None:
            raise DomainError("Resource admission time must be timezone-aware.")

    def require_available(self, requested: Capacity) -> None:
        self.project_usage.require_available(self.project_limit, requested)
        self.target_usage.require_available(self.target_limit, requested)
