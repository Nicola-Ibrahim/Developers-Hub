from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.projects.result import ProjectDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ReadProject(BaseModel, Query[ProjectDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    project_id: UUID
