from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import ResourceSnapshot
from hub.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.mediator import Command


class RenewDatabase(BaseModel, Command[ResourceSnapshot]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    resource_id: UUID
    expected_revision: int
    expires_at: datetime
