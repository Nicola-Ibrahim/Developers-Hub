from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class RevokeSessionCommand(BaseModel, Command[None]):
    authorization_action: ClassVar[str] = "identity.sessions.revoke"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    session_id: UUID
