from datetime import UTC, datetime

from identity.application.authentication.logout.command import LogoutCommand
from identity.contracts import AuthenticatedPrincipal
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import command_handler


@command_handler(LogoutCommand)
class LogoutHandler:
    def __init__(
        self,
        sessions: SessionRepository,
        principal: AuthenticatedPrincipal,
    ) -> None:
        self.sessions = sessions
        self.principal = principal

    async def execute(self, command: LogoutCommand) -> None:
        now = datetime.now(UTC)
        session = await self.sessions.load_for_revocation(
            self.principal.user_id, self.principal.session_id
        )
        if session is None:
            return None
        revoked = session.revoke(now)
        if revoked is session:
            return None
        await self.sessions.save(revoked)
