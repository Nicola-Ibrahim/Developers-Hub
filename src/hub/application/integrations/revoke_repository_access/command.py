from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.integrations.revoke_repository_access.result import RepositoryAccessRevoked
from shared.mediator import Command


class RevokeRepositoryAccessCommand(BaseModel, Command[RepositoryAccessRevoked]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repository_access.revoke"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    user_id: UUID
