from pydantic import BaseModel, ConfigDict, Field

from identity.application.shared.results import SessionLogout
from shared.mediator import Command


class LogoutCommand(BaseModel, Command[SessionLogout]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    session_token: str = Field(repr=False)
