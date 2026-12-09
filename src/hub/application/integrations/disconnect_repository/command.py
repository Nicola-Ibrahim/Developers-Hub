from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.integrations.disconnect_repository.result import RepositoryDisconnected
from shared.mediator import Command


class DisconnectRepositoryCommand(BaseModel, Command[RepositoryDisconnected]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.disconnect"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
