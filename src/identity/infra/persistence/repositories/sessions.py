"""SQLAlchemy repository for browser session state."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from identity.domain.aggregates.session import Session
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.records import (
    AccountSessionDetails,
    SessionAuthenticationState,
)
from identity.domain.value_objects.session_expiry import SessionExpiry
from identity.infra.persistence.models.session import SessionRow


class SQLAlchemySessionRepository(SessionRepository):
    """Persist session aggregate operations using one caller-owned SQL session."""

    def __init__(
        self,
        session: AsyncSession,
        users: UserRepository,
    ) -> None:
        self._session = session
        self._users = users
        self._locked_rows: dict[UUID, SessionRow] = {}

    @staticmethod
    def _domain_session(row: SessionRow) -> Session:
        return Session(
            row.id,
            row.user_id,
            row.created_at,
            row.last_seen_at,
            SessionExpiry(row.idle_expires_at, row.absolute_expires_at),
            row.revoked_at,
            row.credential_version,
        )

    async def session_authority(self, session_id: UUID) -> tuple[UUID | None, bool]:
        owner_id = await self._session.scalar(
            select(SessionRow.user_id).where(SessionRow.id == session_id)
        )
        return owner_id, owner_id is not None

    async def create_login_session(
        self,
        *,
        session_id: UUID,
        user_id: UUID,
        credential_version: int,
        expiry: SessionExpiry,
        token_digest: str,
        csrf_digest: str,
        now: datetime,
    ) -> Session:
        row = SessionRow(
            id=session_id,
            user_id=user_id,
            token_digest=token_digest,
            csrf_digest=csrf_digest,
            credential_version=credential_version,
            created_at=now,
            last_seen_at=now,
            idle_expires_at=expiry.idle_at,
            absolute_expires_at=expiry.absolute_at,
        )
        self._session.add(row)
        await self._session.flush()
        self._locked_rows[row.id] = row
        return self._domain_session(row)

    async def load_authentication_state(
        self,
        *,
        token_digest: str,
        session_id: UUID,
        lock_for_mutation: bool = False,
    ) -> SessionAuthenticationState | None:
        snapshot = await self._session.scalar(
            select(SessionRow).where(
                SessionRow.token_digest == token_digest, SessionRow.id == session_id
            )
        )
        if snapshot is None:
            return None
        if lock_for_mutation:
            user = await self._users.load_session_account(snapshot.user_id, lock_for_update=True)
            row = await self._session.scalar(
                select(SessionRow)
                .where(SessionRow.id == snapshot.id, SessionRow.token_digest == token_digest)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
            if row is not None:
                self._locked_rows[row.id] = row
        else:
            row = snapshot
            user = await self._users.load_session_account(snapshot.user_id, shared_lock=True)
        if row is None or row.user_id != snapshot.user_id or user is None:
            return None
        self._locked_rows[row.id] = row
        return SessionAuthenticationState(
            session=self._domain_session(row),
            account=AccountSessionDetails(
                user.user_id,
                user.user_name,
                user.active,
                user.credential_version,
            ),
            csrf_digest=row.csrf_digest,
        )

    async def rotate_csrf(self, session_id: UUID, csrf_digest: str) -> None:
        row = self._locked_rows.get(session_id)
        if row is None:
            row = await self._session.scalar(
                select(SessionRow).where(SessionRow.id == session_id).with_for_update()
            )
            if row is not None:
                self._locked_rows[row.id] = row
        if row is None:
            raise ValueError("Session must be loaded by this repository before it can be updated.")
        row.csrf_digest = csrf_digest

    async def logout_all(self, user_id: UUID, now: datetime) -> int:
        result = await self._session.execute(
            update(SessionRow)
            .where(SessionRow.user_id == user_id, SessionRow.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        count = int(getattr(result, "rowcount", 0) or 0)
        return count

    async def revoke_user_sessions(self, user_id: UUID, now: datetime) -> None:
        await self._session.execute(
            update(SessionRow)
            .where(SessionRow.user_id == user_id, SessionRow.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    async def list_sessions(
        self,
        user_id: UUID,
        current_session_id: UUID,
        now: datetime,
        *,
        limit: int = 50,
        before: tuple[datetime, UUID] | None = None,
        current: bool | None = None,
    ) -> tuple[Session, ...]:
        query = select(SessionRow).where(
            SessionRow.user_id == user_id,
            SessionRow.revoked_at.is_(None),
            SessionRow.idle_expires_at > now,
            SessionRow.absolute_expires_at > now,
        )
        if before is not None:
            query = query.where(tuple_(SessionRow.created_at, SessionRow.id) < before)
        if current is not None:
            query = query.where(
                SessionRow.id == current_session_id
                if current
                else SessionRow.id != current_session_id
            )
        rows = (
            await self._session.scalars(
                query.order_by(SessionRow.created_at.desc(), SessionRow.id.desc()).limit(limit)
            )
        ).all()
        return tuple(self._domain_session(row) for row in rows)

    async def load_for_revocation(self, user_id: UUID, session_id: UUID) -> Session | None:
        locked = self._locked_rows.get(session_id)
        if locked is not None:
            return self._domain_session(locked) if locked.user_id == user_id else None
        row = await self._session.scalar(
            select(SessionRow)
            .where(SessionRow.user_id == user_id, SessionRow.id == session_id)
            .with_for_update()
        )
        if row is None:
            return None
        self._locked_rows[row.id] = row
        return self._domain_session(row)

    async def save(self, session: Session) -> None:
        row = self._locked_rows.get(session.id)
        if row is None or row.user_id != session.user_id:
            raise ValueError("Session must be loaded by this repository before it can be saved.")
        row.revoked_at = session.revoked_at
        row.last_seen_at = session.last_seen_at
        row.idle_expires_at = session.expiry.idle_at
