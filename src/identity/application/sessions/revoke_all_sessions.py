from datetime import UTC, datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from identity.application.interfaces.sessions import SessionRepository
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Command, command_handler


class RevokeAllSessionsCommand(BaseModel, Command[int]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="identity.sessions.revoke_all"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)


@command_handler(RevokeAllSessionsCommand)
class RevokeAllSessionsHandler:
    def __init__(self, sessions: SessionRepository, principal: AuthenticatedPrincipal) -> None:
        self.sessions = sessions
        self.principal = principal

    async def execute(self, command: RevokeAllSessionsCommand) -> int:
        now = datetime.now(UTC)
        return await self.sessions.revoke_all(self.principal.user_id, now)
