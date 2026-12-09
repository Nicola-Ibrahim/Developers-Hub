from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from hub.application.projects.result import ProjectDetails
from shared.mediator import Command


class CreateProjectCommand(BaseModel, Command[ProjectDetails]):
    authorization_mode: ClassVar[str] = "internal"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "projects.create"
    authorization_resource: ClassVar[str] = "project"

    name: str
    owning_team: str
    environments: tuple[str, ...]
