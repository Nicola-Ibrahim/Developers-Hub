from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from shared.mediator import Query


class ListRepositoriesQuery(BaseModel, Query[tuple[RepositoryDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.list"
    authorization_resource: ClassVar[str] = "repository"

    actor_id: UUID | None = None
    project_id: UUID | None = None
    visibility: Literal["all", "assigned"] | None = None
