from pydantic import BaseModel, ConfigDict, Field

from shared.mediator import Command


class CompletePasswordSetupCommand(BaseModel, Command[bool]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    secret: str = Field(repr=False)
    new_password: str = Field(repr=False)
