from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import ApiTokenRevocation
from shared.mediator import Command


class RevokeApiTokenCommand(BaseModel, Command[ApiTokenRevocation]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
    authorization_action: ClassVar[str] = "identity.tokens.revoke_system"

    token_id: UUID
