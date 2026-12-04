from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from devops_platform.application.software_delivery.shared.models import DeliveryStepDetails
from shared.mediator import Command


@dataclass(frozen=True)
class ResourceAttachmentSpec:
    template_id: str
    version: str
    target_id: str
    size_id: str
    ttl_seconds: int


class AttachDatabase(BaseModel, Command[DeliveryStepDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext | BrowserTargetAccess
    application_id: UUID
    request: ResourceAttachmentSpec
    idempotency_key: str
    now: datetime
