from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.resource_management.read_models import ResourceDetails
from shared.mediator import Query


class ListResourcesQuery(BaseModel, Query[tuple[ResourceDetails, ...]]):
    authorization_action: ClassVar[str] = "resources.list"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID
    after: UUID | None
    limit: int = Field(ge=1, le=100)
    status: str | None = None
