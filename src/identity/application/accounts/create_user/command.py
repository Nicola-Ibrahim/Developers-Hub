from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.application.shared.results import UserCreated
from shared.mediator import Command


class CreateUserCommand(BaseModel, Command[UserCreated]):
    authorization_mode: ClassVar[str] = "internal"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
    authorization_action: ClassVar[str] = "identity.users.create"

    user_name: str
    password: str = Field(repr=False)
    actor_id: UUID | None = None
