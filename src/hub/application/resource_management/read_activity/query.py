from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.resources import ResourceActivity
from shared.mediator import Query


class ListResourceActivityQuery(BaseModel, Query[tuple[ResourceActivity, ...]]):
    authorization_action: ClassVar[str] = "resources.activity.list"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID
    limit: int = Field(default=50, ge=1, le=100)
    after: tuple[datetime, UUID] | None = None
    event_type: str | None = None
    since: datetime | None = None
    until: datetime | None = None
