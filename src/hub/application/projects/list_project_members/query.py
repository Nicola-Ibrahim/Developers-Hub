from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Query

type ProjectMemberDetails = tuple[UUID, str, str, bool]


class ListProjectMembersQuery(BaseModel, Query[tuple[ProjectMemberDetails, ...]]):
    authorization_action: ClassVar[str] = "projects.members.list"
    authorization_resource: ClassVar[str] = "project"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID
