from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import Command


class DeactivateUserCommand(BaseModel, Command[None]):
    authorization_mode: ClassVar[str] = "internal"
    authorization_action: ClassVar[str] = "identity.users.deactivate"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    user_id: UUID
