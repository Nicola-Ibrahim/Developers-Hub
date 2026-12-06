from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class BootstrapProjectAdmin(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "projects.admin.bootstrap"

    user_id: UUID
    project_id: UUID
    now: datetime
