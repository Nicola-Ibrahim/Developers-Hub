from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.delivery import WorkflowRunDetails
from shared.mediator import Query


class GetWorkflowRunQuery(BaseModel, Query[WorkflowRunDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflow_runs.get"
    authorization_resource: ClassVar[str] = "workflow"
    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")
