from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.integrations.disconnect_provider.result import ProviderDisconnected
from shared.mediator import Command


class DisconnectProviderCommand(BaseModel, Command[ProviderDisconnected]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.disconnect"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    connector_id: UUID
