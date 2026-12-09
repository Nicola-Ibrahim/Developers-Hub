from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.delivery import WorkflowDetails
from shared.mediator import Query


class ListWorkflowsQuery(BaseModel, Query[tuple[WorkflowDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflows.list"
    authorization_resource: ClassVar[str] = "workflow"
    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
