from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.application.shared.results import PasswordChanged
from shared.mediator import Command


class ChangePasswordCommand(BaseModel, Command[PasswordChanged]):
    authorization_action: ClassVar[str] = "identity.password.change"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    current_password: str = Field(repr=False)
    new_password: str = Field(repr=False)
    actor_id: UUID | None = None
    actor_name: str | None = None
