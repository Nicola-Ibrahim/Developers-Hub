from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from devops_platform.application.software_delivery.shared.models import (
    DeploymentDetails,
    DeploymentStatus,
)
from shared.dispatch import Query


class ReadDeploymentHistory(BaseModel, Query[tuple[DeploymentDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext | BrowserTargetAccess
    application_id: UUID
    limit: int = Field(default=50, ge=1, le=100)
    after: tuple[datetime, UUID] | None = None
    status: DeploymentStatus | None = None
