from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.delivery import WorkflowRunDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class ListWorkflowRuns(BaseModel, Query[tuple[WorkflowRunDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflow_runs.list"
    access: AccessContext
    repository_id: UUID
    workflow_id: str | None = Field(default=None, pattern=r"^[0-9]{1,20}$")
