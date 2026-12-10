from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class ActivateUserCommand(BaseModel, Command[None]):
    authorization_mode: ClassVar[str] = "internal"
    authorization_action: ClassVar[str] = "identity.users.activate"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    user_id: UUID
