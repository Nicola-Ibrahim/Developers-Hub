from datetime import UTC, datetime

from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.application.shared.results import SessionsRevoked
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import command_handler


@command_handler(RevokeAllSessionsCommand)
class RevokeAllSessionsHandler:
    def __init__(self, sessions: SessionRepository) -> None:
        self.sessions = sessions

    async def execute(self, command: RevokeAllSessionsCommand) -> SessionsRevoked:
        assert command.actor_id is not None
        now = datetime.now(UTC)
        count = await self.sessions.logout_all(command.actor_id, now)
        return SessionsRevoked(command.actor_id, count)
