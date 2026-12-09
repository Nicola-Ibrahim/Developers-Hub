from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import ActiveProjectSelected
from shared.mediator import Command


class SelectActiveProjectCommand(BaseModel, Command[ActiveProjectSelected]):
    authorization_action: ClassVar[str] = "identity.projects.select_active"
    authorization_resource: ClassVar[str] = "session"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    project_id: UUID
    actor_id: UUID | None = None
    authenticated_session_id: UUID | None = None
