from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import RepositoryDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListRepositories(BaseModel, Query[tuple[RepositoryDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.repositories.list"

    access: AccessContext
