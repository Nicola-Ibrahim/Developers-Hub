"""Application identity within a project, independent of deployment targets."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

ApplicationStatus = Literal["pending", "ready", "failed", "deleting", "deleted"]


@dataclass(frozen=True, slots=True)
class Application:
    id: UUID
    project_id: UUID
    owner_id: UUID
    name: str
    template_id: str
    template_version: str
    status: ApplicationStatus
    created_at: datetime
    updated_at: datetime
    resource_id: UUID | None = None
