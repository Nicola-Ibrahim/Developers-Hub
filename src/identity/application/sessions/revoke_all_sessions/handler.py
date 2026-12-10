from datetime import UTC, datetime

from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.contracts import AuthenticatedPrincipal
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import command_handler


@command_handler(RevokeAllSessionsCommand)
class RevokeAllSessionsHandler:
    def __init__(self, sessions: SessionRepository, principal: AuthenticatedPrincipal) -> None:
        self.sessions = sessions
        self.principal = principal

    async def execute(self, command: RevokeAllSessionsCommand) -> int:
        now = datetime.now(UTC)
        return await self.sessions.logout_all(self.principal.user_id, now)
