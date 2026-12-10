from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class RevokeAllSessionsCommand(BaseModel, Command[int]):
    authorization_action: ClassVar[str] = "identity.sessions.revoke_all"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
