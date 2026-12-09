from datetime import UTC, datetime

from identity.application.authentication.logout.command import LogoutCommand
from identity.application.shared.results import SessionLogout
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import command_handler


@command_handler(LogoutCommand)
class LogoutHandler:
    def __init__(
        self,
        sessions: SessionRepository,
    ) -> None:
        self.sessions = sessions

    async def execute(self, command: LogoutCommand) -> SessionLogout:
        assert command.actor_id is not None
        assert command.authenticated_session_id is not None
        now = datetime.now(UTC)
        session = await self.sessions.load_for_revocation(
            command.actor_id, command.authenticated_session_id
        )
        if session is None:
            return SessionLogout(None, revoked=False)
        revoked = session.revoke(now)
        if revoked is session:
            return SessionLogout(session.id, revoked=False)
        await self.sessions.save(revoked)
        return SessionLogout(session.id, revoked=True)
