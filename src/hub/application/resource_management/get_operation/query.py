from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resource_management.read_models import OperationDetails
from hub.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.mediator import Query


class ReadOperation(BaseModel, Query[OperationDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    operation_id: UUID
