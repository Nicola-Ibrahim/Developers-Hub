from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr

from hub.application.interfaces.integrations import ConnectorDetails
from shared.mediator import Command


class ConnectProviderCommand(BaseModel, Command[ConnectorDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.connect"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    access_token: SecretStr
    now: datetime
