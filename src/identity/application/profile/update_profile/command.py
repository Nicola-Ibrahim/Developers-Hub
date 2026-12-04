from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.domain.records import AccountProfile
from shared.mediator import Command


class UpdateProfileCommand(BaseModel, Command[AccountProfile]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID
    display_name: str | None
