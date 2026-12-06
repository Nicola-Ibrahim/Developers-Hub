from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.shared.dto import AccessContext
from shared.mediator import Command


class RevokeRepositoryAccess(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repository_access.revoke"

    access: AccessContext
    repository_id: UUID
    user_id: UUID
