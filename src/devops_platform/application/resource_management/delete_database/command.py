from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.mediator import Command


class DeleteDatabase(BaseModel, Command[AcceptedDatabaseRequest]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    resource_id: UUID
