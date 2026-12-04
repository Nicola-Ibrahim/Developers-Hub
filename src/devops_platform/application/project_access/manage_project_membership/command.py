from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.shared.dto import AccessContext
from shared.mediator import Command


class ManageProjectMembership(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    project_id: UUID
    user_id: UUID
    role: str | None
    now: datetime
