from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.projects.result import ProjectRegistrationDetails
from devops_platform.application.shared.dto import AccessContext
from shared.mediator import Query


class ReadProject(BaseModel, Query[ProjectRegistrationDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    project_id: UUID
