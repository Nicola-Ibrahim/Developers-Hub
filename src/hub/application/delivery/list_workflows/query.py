from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.delivery import WorkflowDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListWorkflows(BaseModel, Query[tuple[WorkflowDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflows.list"
    access: AccessContext
    repository_id: UUID
