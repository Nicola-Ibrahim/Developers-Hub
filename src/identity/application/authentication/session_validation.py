"""Authoritative browser-session validation used only by the Identity Facade."""

from datetime import UTC, datetime
from uuid import UUID

from identity.application.interfaces.security import TokenHasher
from identity.application.interfaces.sessions import (
    SessionRepository,
)
from identity.contracts import AuthenticatedPrincipal
from identity.domain.errors import SessionAuthenticationRejected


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
) -> AuthenticatedPrincipal:
    if csrf_required and csrf_token is None:
        raise SessionAuthenticationRejected()
    state = await repository.load_authentication_state(
        token_digest=hasher.digest(session_token),
        session_id=session_id,
        lock_for_mutation=lock_for_mutation,
    )
    if state is None:
        raise SessionAuthenticationRejected()
    # Loading may have waited on account/session locks. Capture time only after
    # those locks have been resolved so a session cannot pass an obsolete check.
    now = datetime.now(UTC)
    if state.user.id != user_id or state.session.id != session_id:
        raise SessionAuthenticationRejected()
    if csrf_required and (csrf_token is None or not hasher.matches(csrf_token, state.csrf_digest)):
        raise SessionAuthenticationRejected()
    touched = state.session.refresh(user=state.user, at=now)
    if touched is not state.session:
        await repository.save(touched)
    return AuthenticatedPrincipal(state.user.id, touched.id)
