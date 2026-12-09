from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.delivery.trigger_workflow.result import WorkflowTriggered
from shared.mediator import Command


class TriggerWorkflowCommand(BaseModel, Command[WorkflowTriggered]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflows.trigger"
    authorization_resource: ClassVar[str] = "workflow"
    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    workflow_id: str = Field(pattern=r"^[0-9]{1,20}$")
    branch: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9._/-]+$")
    inputs: dict[str, str] = Field(default_factory=dict, max_length=20)
