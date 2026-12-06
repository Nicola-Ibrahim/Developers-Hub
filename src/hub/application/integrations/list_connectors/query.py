from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import ConnectorDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListConnectors(BaseModel, Query[tuple[ConnectorDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.list"

    access: AccessContext
