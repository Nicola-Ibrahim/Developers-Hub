from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.shared.dto import AccessContext
from shared.mediator import Command


class TriggerWorkflow(BaseModel, Command[None]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.workflows.trigger"
    access: AccessContext
    repository_id: UUID
    workflow_id: str = Field(pattern=r"^[0-9]{1,20}$")
    branch: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9._/-]+$")
    inputs: dict[str, str] = Field(default_factory=dict, max_length=20)
