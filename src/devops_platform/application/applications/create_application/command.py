from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.software_delivery.shared.models import ApplicationDetails
from shared.mediator import Command


@dataclass(frozen=True)
class ApplicationRegistration:
    environment_id: UUID
    name: str
    template_id: str
    template_version: str


class CreateApplication(BaseModel, Command[tuple[ApplicationDetails, bool]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext
    request: ApplicationRegistration
    idempotency_key: str
    now: datetime
