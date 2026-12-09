from datetime import UTC, datetime

from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.application.shared.results import SessionRevocation
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import command_handler


@command_handler(RevokeSessionCommand)
class RevokeSessionHandler:
    def __init__(self, sessions: SessionRepository) -> None:
        self.sessions = sessions

    async def execute(self, command: RevokeSessionCommand) -> SessionRevocation:
        assert command.actor_id is not None
        now = datetime.now(UTC)
        session = await self.sessions.load_for_revocation(command.actor_id, command.session_id)
        if session is None:
            return SessionRevocation(command.session_id, revoked=False)
        revoked = session.revoke(now)
        if revoked is session:
            return SessionRevocation(command.session_id, revoked=False)
        await self.sessions.save(revoked)
        return SessionRevocation(command.session_id, revoked=True)
