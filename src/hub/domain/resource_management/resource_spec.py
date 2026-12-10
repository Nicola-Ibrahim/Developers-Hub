"""Approved resource catalog selection."""

from dataclasses import dataclass

from hub.domain.errors import DomainError
from hub.domain.resource_management.capacity import Capacity


@dataclass(frozen=True, slots=True)
class ResourceSpec:
    template_id: str
    version: str
    target_id: str
    size_id: str
    cpu_millis: int = 0
    memory_bytes: int = 0
    storage_bytes: int = 0
    max_lifetime_seconds: int = 86400
    storage_enforcement: str = "reservation_only"

    @property
    def capacity(self) -> Capacity:
        return Capacity(1, self.cpu_millis, self.memory_bytes, self.storage_bytes)

    def __post_init__(self) -> None:
        if not all(
            value and len(value) <= 100
            for value in (self.template_id, self.version, self.target_id, self.size_id)
        ):
            raise DomainError("Resource specification is invalid.")
        capacities = (self.cpu_millis, self.memory_bytes, self.storage_bytes)
        if (
            any(
                isinstance(value, bool) or not isinstance(value, int) or value < 0
                for value in capacities
            )
            or isinstance(self.max_lifetime_seconds, bool)
            or not isinstance(self.max_lifetime_seconds, int)
            or self.max_lifetime_seconds <= 0
            or self.storage_enforcement != "reservation_only"
        ):
            raise DomainError("Resource capacity is invalid.")
