from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.application.authentication.login.result import LoginResult
from shared.mediator import Command


class LoginCommand(BaseModel, Command[LoginResult]):
    authorization_mode: ClassVar[str] = "public"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    user_name: str
    password: str = Field(min_length=1, max_length=1024, repr=False)
    project_id: UUID | None
