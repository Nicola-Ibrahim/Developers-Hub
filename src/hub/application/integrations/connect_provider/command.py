from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr

from hub.application.interfaces.integrations import ProviderIntegrationDetails
from shared.mediator import Command


class ConnectProviderCommand(BaseModel, Command[ProviderIntegrationDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.connect"
    authorization_resource: ClassVar[str] = "repository"

    project_id: UUID | None = None
    access_token: SecretStr
    now: datetime
