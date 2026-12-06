from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import AvailableRepository
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListAvailableRepositories(BaseModel, Query[tuple[AvailableRepository, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.available.list"

    access: AccessContext
    connector_id: UUID
