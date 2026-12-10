"""Authoritative browser-session validation used only by the Identity Facade."""

from datetime import UTC, datetime
from uuid import UUID

from identity.application.interfaces.security import TokenHasher
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.records import SessionAuthenticationState, SessionPrincipal
from identity.domain.session_errors import SessionAuthenticationRejected


async def authenticate_session(
    repository: SessionRepository,
    hasher: TokenHasher,
    session_token: str,
    user_id: UUID,
    session_id: UUID,
    *,
    csrf_required: bool = False,
    csrf_token: str | None = None,
    lock_for_mutation: bool = False,
) -> SessionPrincipal:
    if csrf_required and csrf_token is None:
        raise SessionAuthenticationRejected()
    now = datetime.now(UTC)
    state = await repository.load_authentication_state(
        token_digest=hasher.digest(session_token),
        session_id=session_id,
        lock_for_mutation=lock_for_mutation,
    )
    if state is None:
        raise SessionAuthenticationRejected()
    return await principal_from_authentication_state(
        repository,
        hasher,
        state,
        expected_user_id=user_id,
        session_id=session_id,
        now=now,
        csrf_required=csrf_required,
        csrf_token=csrf_token,
    )


async def principal_from_authentication_state(
    repository: SessionRepository,
    hasher: TokenHasher,
    state: SessionAuthenticationState,
    *,
    expected_user_id: UUID,
    session_id: UUID,
    now: datetime,
    csrf_required: bool,
    csrf_token: str | None,
) -> SessionPrincipal:
    if (
        state.account.user_id != expected_user_id
        or state.session.id != session_id
        or not state.session.accepts(
            now=now,
            user_active=state.account.active,
            credential_version=state.account.credential_version,
        )
    ):
        raise SessionAuthenticationRejected()
    if csrf_required and (csrf_token is None or not hasher.matches(csrf_token, state.csrf_digest)):
        raise SessionAuthenticationRejected()
    touched = state.session.touch(now)
    if touched is not state.session:
        await repository.save(touched)
    return SessionPrincipal(state.account.user_id, state.account.user_name, touched.id)
