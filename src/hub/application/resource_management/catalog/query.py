from pydantic import BaseModel, ConfigDict

from hub.application.shared.dto import AccessContext, CatalogResult
from shared.mediator import Query


class ListCatalog(BaseModel, Query[CatalogResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
