from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.shared.dto import AccessContext
from hub.application.software_delivery.shared.models import (
    ApplicationDetails,
    WorkloadStatus,
)
from shared.mediator import Query


class ReadApplications(BaseModel, Query[tuple[ApplicationDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext
    limit: int = Field(default=50, ge=1, le=100)
    after: tuple[datetime, UUID] | None = None
    status: WorkloadStatus | None = None
    environment_id: UUID | None = None
