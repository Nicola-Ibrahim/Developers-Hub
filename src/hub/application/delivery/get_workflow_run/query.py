from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.delivery import WorkflowRunDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class GetWorkflowRun(BaseModel, Query[WorkflowRunDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflow_runs.get"
    access: AccessContext
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")
