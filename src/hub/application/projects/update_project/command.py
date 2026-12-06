from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.projects.result import ProjectDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Command


class UpdateProject(BaseModel, Command[ProjectDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "projects.update"
    access: AccessContext
    project_id: UUID
    name: str = Field(min_length=1, max_length=100)
