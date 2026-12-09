from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.projects.result import ProjectDetails
from shared.mediator import Command


class UpdateProjectCommand(BaseModel, Command[ProjectDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "projects.update"
    authorization_resource: ClassVar[str] = "project"
    actor_id: UUID | None = None
    project_id: UUID
    name: str = Field(min_length=1, max_length=100)
