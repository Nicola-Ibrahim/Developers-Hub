from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateUserCommand(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    user_name: str
    password: str = Field(repr=False)
    actor_id: UUID | None = None
