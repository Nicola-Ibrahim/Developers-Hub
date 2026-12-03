from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from devops_platform.application.interfaces.resources import ResourceActivity
from devops_platform.domain.value_objects.access_context import AccessContext
from shared.dispatch import Query


class ReadResourceActivity(BaseModel, Query[tuple[ResourceActivity, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    project_id: UUID
    limit: int = Field(default=50, ge=1, le=100)
    after: tuple[datetime, UUID] | None = None
    event_type: str | None = None
    since: datetime | None = None
    until: datetime | None = None
