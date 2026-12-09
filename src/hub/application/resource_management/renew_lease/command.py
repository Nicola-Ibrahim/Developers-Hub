from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import ResourceSnapshot
from shared.mediator import Command


class RenewDatabaseCommand(BaseModel, Command[ResourceSnapshot]):
    authorization_action: ClassVar[str] = "resources.lease.renew"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID | None = None
    resource_id: UUID
    expected_revision: int
    expires_at: datetime
