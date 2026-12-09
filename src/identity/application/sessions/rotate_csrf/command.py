from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import CsrfTokenRotated
from shared.mediator import Command


class RotateCsrfCommand(BaseModel, Command[CsrfTokenRotated]):
    authorization_action: ClassVar[str] = "identity.csrf.rotate"
    authorization_resource: ClassVar[str] = "session"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID | None = None
    authenticated_session_id: UUID | None = None
