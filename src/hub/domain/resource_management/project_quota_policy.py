"""Default resource quota assigned when a project is registered."""

from dataclasses import dataclass

from hub.domain.resource_management.capacity import Capacity


@dataclass(frozen=True, slots=True)
class ProjectQuotaPolicy:
    default_capacity: Capacity = Capacity(3, 2000, 2147483648, 5368709120)
