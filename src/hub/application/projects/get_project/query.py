from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.projects.result import ProjectDetails
from shared.mediator import Query


class GetProjectQuery(BaseModel, Query[ProjectDetails]):
    authorization_action: ClassVar[str] = "projects.get"
    authorization_resource: ClassVar[str] = "project"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID
