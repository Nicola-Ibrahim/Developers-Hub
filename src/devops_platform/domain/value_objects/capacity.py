"""Resource capacity and quota invariants."""

from dataclasses import dataclass

from devops_platform.domain.errors import DomainError


@dataclass(frozen=True, slots=True)
class Capacity:
    resources: int
    cpu_millis: int
    memory_bytes: int
    storage_bytes: int

    def __post_init__(self) -> None:
        values = (self.resources, self.cpu_millis, self.memory_bytes, self.storage_bytes)
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in values
        ):
            raise DomainError("Capacity values must be non-negative integers.")

    def require_available(self, limit: "Capacity", requested: "Capacity") -> None:
        current_values = (self.resources, self.cpu_millis, self.memory_bytes, self.storage_bytes)
        limits = (limit.resources, limit.cpu_millis, limit.memory_bytes, limit.storage_bytes)
        additions = (
            requested.resources,
            requested.cpu_millis,
            requested.memory_bytes,
            requested.storage_bytes,
        )
        if any(
            current + addition > maximum
            for current, maximum, addition in zip(current_values, limits, additions, strict=True)
        ):
            raise DomainError("Resource quota would be exceeded.")
