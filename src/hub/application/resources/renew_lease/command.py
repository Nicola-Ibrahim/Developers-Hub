from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resources.read_models import ResourceDetails
from shared.mediator import Command


class RenewDatabaseLeaseCommand(BaseModel, Command[ResourceDetails]):
    authorization_action: ClassVar[str] = "resources.lease.renew"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID
    expected_revision: int
    expires_at: datetime
