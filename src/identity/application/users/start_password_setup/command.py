from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.users.start_password_setup.result import PasswordSetupStarted
from shared.mediator import Command


class StartPasswordSetupCommand(BaseModel, Command[PasswordSetupStarted]):
    authorization_mode: ClassVar[str] = "internal"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
    authorization_action: ClassVar[str] = "identity.password_setup.start"

    user_id: UUID
