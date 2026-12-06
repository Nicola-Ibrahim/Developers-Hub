from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from hub.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.mediator import Command


class DeleteDatabase(BaseModel, Command[AcceptedDatabaseRequest]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    resource_id: UUID
