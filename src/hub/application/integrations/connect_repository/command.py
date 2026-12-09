from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from shared.mediator import Command


class ConnectRepositoryCommand(BaseModel, Command[RepositoryDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.connect"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    connector_id: UUID
    provider_repository_id: str
