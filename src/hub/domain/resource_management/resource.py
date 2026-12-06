"""Temporary developer resource entity."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from hub.domain.resource_management.lease import ResourceLease
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.statuses import DesiredState, ResourceStatus


@dataclass(frozen=True, slots=True)
class Resource:
    id: UUID
    project_id: UUID
    environment_id: UUID | None
    owner_id: UUID
    installation_id: UUID
    name: ResourceName
    specification: ResourceSpec
    lease: ResourceLease
    desired_state: DesiredState
    status: ResourceStatus
    revision: int
    generation: int
    created_at: datetime
    failure_code: str | None = None
