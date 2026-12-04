from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from devops_platform.application.software_delivery.shared.models import DeploymentDetails
from shared.mediator import Command


@dataclass(frozen=True)
class DeploymentSpec:
    image_digest: str
    target_id: str = "local"


class DeployApplication(BaseModel, Command[DeploymentDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    access: AccessContext | BrowserTargetAccess
    application_id: UUID
    request: DeploymentSpec
    idempotency_key: str
    now: datetime
