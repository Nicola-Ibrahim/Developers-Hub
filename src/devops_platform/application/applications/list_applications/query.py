from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from devops_platform.application.software_delivery.shared.models import (
    ApplicationDetails,
    WorkloadStatus,
)
from devops_platform.domain.value_objects.access_context import AccessContext
from shared.dispatch import Query


class ReadApplications(BaseModel, Query[tuple[ApplicationDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext
    limit: int = Field(default=50, ge=1, le=100)
    after: tuple[datetime, UUID] | None = None
    status: WorkloadStatus | None = None
    environment_id: UUID | None = None
