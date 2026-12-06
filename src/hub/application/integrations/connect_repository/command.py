from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Command


class ConnectRepository(BaseModel, Command[RepositoryDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.connect"

    access: AccessContext
    connector_id: UUID
    provider_repository_id: str
