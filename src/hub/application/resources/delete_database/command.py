from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resources.request_database.result import (
    AcceptedDatabaseRequest,
)
from shared.mediator import Command


class DeleteDatabaseCommand(BaseModel, Command[AcceptedDatabaseRequest]):
    authorization_action: ClassVar[str] = "resources.database.delete"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID
