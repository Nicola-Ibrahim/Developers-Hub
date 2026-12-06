from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class DisconnectProvider(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.disconnect"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    connector_id: UUID
