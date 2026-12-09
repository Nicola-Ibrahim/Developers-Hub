from datetime import UTC, datetime

from identity.application.authentication.logout.command import LogoutCommand
from identity.application.interfaces.security import TokenHasher
from identity.application.shared.results import SessionLogout
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import command_handler


@command_handler(LogoutCommand)
class LogoutHandler:
    def __init__(
        self,
        sessions: SessionRepository,
        hasher: TokenHasher,
    ) -> None:
        self.sessions = sessions
        self.hasher = hasher

    async def execute(self, command: LogoutCommand) -> SessionLogout:
        token_digest = self.hasher.digest(command.session_token)
        now = datetime.now(UTC)
        session_id = await self.sessions.logout(token_digest, now)
        return SessionLogout(session_id, revoked=session_id is not None)
