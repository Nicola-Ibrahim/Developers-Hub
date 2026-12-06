from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class GrantRepositoryAccess(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repository_access.grant"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    user_id: UUID
    role: str
