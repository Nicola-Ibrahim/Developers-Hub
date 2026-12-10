"""Shared idempotent revocation behavior for owned browser sessions."""

from datetime import datetime
from uuid import UUID

from identity.domain.interfaces.session_repository import SessionRepository


async def revoke_session(
    sessions: SessionRepository, *, user_id: UUID, session_id: UUID, at: datetime
) -> None:
    session = await sessions.get_for_update(user_id, session_id)
    if session is None:
        return
    revoked = session.revoke(at)
    if revoked is not session:
        await sessions.save(revoked)
