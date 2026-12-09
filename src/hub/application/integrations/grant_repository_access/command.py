from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.integrations.repository_access import RepositoryAccess
from shared.mediator import Command


class GrantRepositoryAccessCommand(BaseModel, Command[RepositoryAccess]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repository_access.grant"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    user_id: UUID
    role: str
