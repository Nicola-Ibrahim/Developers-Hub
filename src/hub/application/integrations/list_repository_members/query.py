from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryMember
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListRepositoryMembers(BaseModel, Query[tuple[RepositoryMember, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repository_access.list"

    access: AccessContext
    repository_id: UUID
