from datetime import UTC, datetime
from uuid import UUID

from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.security import TokenHasher
from identity.application.shared.principal import principal_for_project
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.records import SessionAuthenticationState, SessionPrincipal
from identity.domain.session_errors import SessionAuthenticationRejected
from shared.mediator import query_handler


async def authenticate_session(
    repository: SessionRepository,
    hasher: TokenHasher,
    session_token: str,
    project_id: UUID | None = None,
    *,
    mutate: bool = False,
    csrf_token: str | None = None,
    lock_for_mutation: bool = False,
) -> SessionPrincipal:
    if mutate and csrf_token is None:
        raise SessionAuthenticationRejected()
    now = datetime.now(UTC)
    state = await repository.load_authentication_state(
        token_digest=hasher.digest(session_token),
        project_id=project_id,
        lock_for_mutation=lock_for_mutation,
    )
    if state is None:
        raise SessionAuthenticationRejected()
    return await principal_from_authentication_state(
        repository,
        hasher,
        state,
        now=now,
        mutate=mutate,
        csrf_token=csrf_token,
    )


async def principal_from_authentication_state(
    repository: SessionRepository,
    hasher: TokenHasher,
    state: SessionAuthenticationState,
    *,
    now: datetime,
    mutate: bool,
    csrf_token: str | None,
) -> SessionPrincipal:
    if not state.session.accepts(
        now=now,
        user_active=state.account.active,
        credential_version=state.account.credential_version,
    ):
        raise SessionAuthenticationRejected()
    if mutate and (csrf_token is None or not hasher.matches(csrf_token, state.csrf_digest)):
        raise SessionAuthenticationRejected()
    touched = state.session.touch(now)
    if touched is not state.session:
        await repository.save(touched)
    return principal_for_project(
        user_id=state.account.user_id,
        user_name=state.account.user_name,
        session_id=touched.id,
        memberships=state.memberships,
        project_id=state.project_id,
        csrf_token="",
    )


@query_handler(AuthenticateSessionQuery)
class AuthenticateSessionHandler:
    def __init__(
        self,
        repository: SessionRepository,
        hasher: TokenHasher,
    ) -> None:
        self.repository = repository
        self.hasher = hasher

    async def execute(self, query: AuthenticateSessionQuery) -> SessionPrincipal:
        return await authenticate_session(
            self.repository,
            self.hasher,
            query.session_token,
            query.project_id,
            mutate=query.mutate,
            csrf_token=query.csrf_token,
            lock_for_mutation=query.mutate,
        )
