from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from shared.mediator import Command


class ChangePasswordCommand(BaseModel, Command[None]):
    authorization_action: ClassVar[str] = "identity.password.change"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    current_password: str = Field(repr=False)
    new_password: str = Field(repr=False)
