from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from devops_platform.application.software_delivery.shared.models import (
    ApplicationDetails,
    DeliveryStepDetails,
)
from shared.mediator import Query


class ReadApplication(BaseModel, Query[tuple[ApplicationDetails, tuple[DeliveryStepDetails, ...]]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext | BrowserTargetAccess
    application_id: UUID
