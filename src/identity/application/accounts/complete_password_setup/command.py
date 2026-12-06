from pydantic import BaseModel, ConfigDict, Field

from identity.application.shared.results import PasswordSetupCompleted
from shared.mediator import Command


class CompletePasswordSetupCommand(BaseModel, Command[PasswordSetupCompleted]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    secret: str = Field(repr=False)
    new_password: str = Field(repr=False)
