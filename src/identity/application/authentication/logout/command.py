from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class LogoutCommand(BaseModel, Command[None]):
    authorization_action: ClassVar[str] = "identity.sessions.logout"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
