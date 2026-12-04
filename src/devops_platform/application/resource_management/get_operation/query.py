from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.resource_management.read_models import OperationDetails
from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.mediator import Query


class ReadOperation(BaseModel, Query[OperationDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    operation_id: UUID
