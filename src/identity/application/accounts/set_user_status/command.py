from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import UserStatusChanged
from shared.mediator import Command


class SetUserStatusCommand(BaseModel, Command[UserStatusChanged]):
    authorization_mode: ClassVar[str] = "internal"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
    authorization_action: ClassVar[str] = "identity.users.status.change"

    actor_id: UUID
    user_id: UUID
    active: bool
