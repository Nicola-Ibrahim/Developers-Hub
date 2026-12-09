from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.delivery.cancel_workflow.result import WorkflowRunCancelled
from shared.mediator import Command


class CancelWorkflowCommand(BaseModel, Command[WorkflowRunCancelled]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflow_runs.cancel"
    authorization_resource: ClassVar[str] = "workflow"
    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")
