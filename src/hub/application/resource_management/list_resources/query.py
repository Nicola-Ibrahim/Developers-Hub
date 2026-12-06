from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.resource_management.read_models import ResourceDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListResources(BaseModel, Query[tuple[ResourceDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    project_id: UUID
    after: UUID | None
    limit: int = Field(ge=1, le=100)
    status: str | None = None
