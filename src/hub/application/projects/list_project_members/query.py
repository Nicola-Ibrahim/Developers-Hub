from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.shared.dto import AccessContext
from shared.mediator import Query

type ProjectMemberDetails = tuple[UUID, str, str, bool]


class ListProjectMembers(BaseModel, Query[tuple[ProjectMemberDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    project_id: UUID
