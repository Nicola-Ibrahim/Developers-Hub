from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.software_delivery.shared.models import WorkloadDetails
from shared.mediator import Command


@dataclass(frozen=True, slots=True)
class LocalPreviewRegistration:
    name: str
    environment_id: UUID
    ttl_seconds: int


class CreateLocalPreview(BaseModel, Command[tuple[WorkloadDetails, bool]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext
    request: LocalPreviewRegistration
    idempotency_key: str
    now: datetime
