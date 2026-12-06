from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class ManageProjectMembership(BaseModel, Command[None]):
    authorization_action: ClassVar[str] = "projects.members.manage"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID
    user_id: UUID
    role: str | None
    now: datetime
