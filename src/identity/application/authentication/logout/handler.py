from datetime import UTC, datetime

from identity.application.authentication.logout.command import LogoutCommand
from identity.application.sessions.revoke_session.revoke import revoke_session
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
        await revoke_session(
            self.sessions,
            user_id=self.principal.user_id,
            session_id=self.principal.session_id,
            at=now,
        )
