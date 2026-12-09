from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resource_management.read_models import OperationDetails
from shared.mediator import Query


class GetOperationQuery(BaseModel, Query[OperationDetails]):
    authorization_action: ClassVar[str] = "resources.operations.get"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID | None = None
    operation_id: UUID
