from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.projects.result import ProjectDetails
from shared.mediator import Query


class ListProjectsQuery(BaseModel, Query[tuple[ProjectDetails, ...]]):
    authorization_action: ClassVar[str] = "projects.list"
    authorization_resource: ClassVar[str] = "project"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
