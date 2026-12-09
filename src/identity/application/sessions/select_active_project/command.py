from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.domain.records import SessionPrincipal
from shared.mediator import Command


class SelectActiveProjectCommand(BaseModel, Command[SessionPrincipal]):
    authorization_action: ClassVar[str] = "identity.projects.select_active"
    authorization_resource: ClassVar[str] = "session"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    session_token: str = Field(repr=False)
    project_id: UUID
