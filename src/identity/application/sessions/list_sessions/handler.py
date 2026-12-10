from datetime import UTC, datetime

from identity.application.sessions.list_sessions.query import ListSessionsQuery
from identity.application.sessions.list_sessions.result import SessionDetails
from identity.contracts import AuthenticatedPrincipal
from identity.domain.interfaces.session_repository import SessionRepository
from shared.mediator import query_handler


@query_handler(ListSessionsQuery)
class ListSessionsHandler:
    def __init__(self, repository: SessionRepository, principal: AuthenticatedPrincipal) -> None:
        self.repository = repository
        self.principal = principal

    async def execute(self, query: ListSessionsQuery) -> tuple[SessionDetails, ...]:
        sessions = await self.repository.list_sessions(
            self.principal.user_id,
            self.principal.session_id,
            datetime.now(UTC),
            limit=query.limit,
            before=query.before,
            current=query.current,
        )
        return tuple(
            SessionDetails(
                session.id,
                session.created_at,
                session.last_seen_at,
                session.expiry.idle_at,
                session.expiry.absolute_at,
                session.id == self.principal.session_id,
            )
            for session in sessions
        )
