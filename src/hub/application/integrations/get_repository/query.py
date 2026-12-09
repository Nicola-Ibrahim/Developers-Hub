from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from shared.mediator import Query


class GetRepositoryQuery(BaseModel, Query[RepositoryDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.get"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
