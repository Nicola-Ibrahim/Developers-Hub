from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class GetRepository(BaseModel, Query[RepositoryDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.get"

    access: AccessContext
    repository_id: UUID
