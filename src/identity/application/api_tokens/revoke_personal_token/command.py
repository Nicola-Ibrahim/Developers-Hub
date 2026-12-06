from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import PersonalTokenRevocation
from shared.mediator import Command


class RevokePersonalTokenCommand(BaseModel, Command[PersonalTokenRevocation]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID
    token_id: UUID
