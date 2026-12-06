from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from shared.mediator import Query


class ListRepositoriesQuery(BaseModel, Query[tuple[RepositoryDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.list"

    actor_id: UUID | None = None
    project_id: UUID | None = None
