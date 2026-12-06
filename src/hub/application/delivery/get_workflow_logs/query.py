from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class GetWorkflowLogs(BaseModel, Query[tuple[tuple[str, str], ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflow_runs.logs.get"
    access: AccessContext
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")
