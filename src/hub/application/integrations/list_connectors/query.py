from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import ConnectorDetails
from shared.mediator import Query


class ListConnectorsQuery(BaseModel, Query[tuple[ConnectorDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.list"
    authorization_resource: ClassVar[str] = "repository"

    project_id: UUID | None = None
