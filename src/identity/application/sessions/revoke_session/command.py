from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import SessionRevocation
from shared.mediator import Command


class RevokeSessionCommand(BaseModel, Command[SessionRevocation]):
    authorization_action: ClassVar[str] = "identity.sessions.revoke"
    authorization_resource: ClassVar[str] = "session"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    session_id: UUID
    actor_id: UUID | None = None
