from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from identity.application.authentication.login.result import LoginResult
from shared.mediator import Command


class LoginCommand(BaseModel, Command[LoginResult]):
    authorization_mode: ClassVar[str] = "public"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024, repr=False)
