"""Identity-owned account and session facts exposed to trusted contexts."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from identity.application.interfaces.security import TokenHasher
from identity.application.interfaces.sessions import SessionRepository
from identity.contracts import (
    AuthenticatedPrincipal,
    IdentityAuthenticationRejected,
    IdentitySessionAuthority,
    IdentityUserDirectory,
    IdentityUserProfile,
)
from identity.infra.persistence.models.user import UserRow


class SQLAlchemyIdentityUserDirectory(IdentityUserDirectory):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def active_user_ids(self, user_ids: tuple[UUID, ...]) -> frozenset[UUID]:
        if not user_ids:
            return frozenset()
        rows = await self._session.scalars(
            select(UserRow.id).where(UserRow.id.in_(user_ids), UserRow.is_active.is_(True))
        )
        return frozenset(rows)

    async def lock_user_ids(self, user_ids: tuple[UUID, ...]) -> frozenset[UUID]:
        if not user_ids:
            return frozenset()
        rows = await self._session.scalars(
            select(UserRow.id)
            .where(UserRow.id.in_(user_ids))
            .order_by(UserRow.id)
            .with_for_update()
        )
        return frozenset(rows)

    async def profiles(self, user_ids: tuple[UUID, ...]) -> tuple[IdentityUserProfile, ...]:
        if not user_ids:
            return ()
        rows = await self._session.execute(
            select(UserRow.id, UserRow.username, UserRow.display_name, UserRow.is_active).where(
                UserRow.id.in_(user_ids)
            )
        )
        return tuple(IdentityUserProfile(*row) for row in rows)


class SQLAlchemyIdentitySessionAuthority(IdentitySessionAuthority):
    def __init__(self, sessions: SessionRepository, hasher: TokenHasher) -> None:
        self._sessions = sessions
        self._hasher = hasher

    async def validate(
        self,
        principal: AuthenticatedPrincipal,
        session_token: str,
        *,
        csrf_token: str | None,
        csrf_required: bool,
        lock_for_mutation: bool,
    ) -> None:
        if csrf_required and csrf_token is None:
            raise IdentityAuthenticationRejected()
        state = await self._sessions.load_authentication_state(
            token_digest=self._hasher.digest(session_token),
            session_id=principal.session_id,
            lock_for_mutation=lock_for_mutation,
        )
        if state is None:
            raise IdentityAuthenticationRejected()
        now = datetime.now(UTC)
        if (
            state.user.id != principal.user_id
            or state.session.id != principal.session_id
            or not state.session.is_valid(user=state.user, now=now)
            or (
                csrf_required
                and (csrf_token is None or not self._hasher.matches(csrf_token, state.csrf_digest))
            )
        ):
            raise IdentityAuthenticationRejected()
