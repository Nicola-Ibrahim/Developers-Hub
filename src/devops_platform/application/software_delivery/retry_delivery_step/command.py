from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from devops_platform.application.software_delivery.shared.models import DeliveryStepDetails
from shared.dispatch import Command


class RetryDeliveryStep(BaseModel, Command[DeliveryStepDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext | BrowserTargetAccess
    application_id: UUID
    step_id: UUID
    now: datetime
