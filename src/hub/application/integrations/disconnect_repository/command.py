from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.shared.dto import AccessContext
from shared.mediator import Command


class DisconnectRepository(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.disconnect"

    access: AccessContext
    repository_id: UUID
