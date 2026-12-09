from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.projects.project_membership import ProjectMembership
from shared.mediator import Command


class BootstrapProjectAdminCommand(BaseModel, Command[ProjectMembership]):
    authorization_mode: ClassVar[str] = "internal"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "projects.admin.bootstrap"
    authorization_resource: ClassVar[str] = "project"

    user_id: UUID
    project_id: UUID
    now: datetime
