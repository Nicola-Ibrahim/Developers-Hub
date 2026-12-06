from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, SecretStr

from hub.application.interfaces.integrations import ConnectorDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Command


class ConnectProvider(BaseModel, Command[ConnectorDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.connect"

    access: AccessContext
    access_token: SecretStr
    now: datetime
