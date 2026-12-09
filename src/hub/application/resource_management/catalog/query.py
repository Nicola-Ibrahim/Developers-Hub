from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.shared.dto import CatalogResult
from shared.mediator import Query


class ListCatalogQuery(BaseModel, Query[CatalogResult]):
    authorization_action: ClassVar[str] = "resources.catalog.list"
    authorization_resource: ClassVar[str] = "catalog"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID | None = None
