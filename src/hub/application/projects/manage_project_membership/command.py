from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.projects.manage_project_membership.result import ProjectMembershipChanged
from shared.mediator import Command


class ManageProjectMembershipCommand(BaseModel, Command[ProjectMembershipChanged]):
    authorization_action: ClassVar[str] = "projects.members.manage"
    authorization_resource: ClassVar[str] = "project_membership"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID
    user_id: UUID
    role: str | None
    now: datetime
