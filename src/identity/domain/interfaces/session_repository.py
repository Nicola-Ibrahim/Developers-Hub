"""Session persistence operations."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from identity.domain.aggregates.session import Session
from identity.domain.records import SessionAuthenticationState
from identity.domain.value_objects.session_expiry import SessionExpiry


class SessionRepository(ABC):
    @abstractmethod
    async def session_authority(self, session_id: UUID) -> tuple[UUID | None, bool]: ...

    @abstractmethod
    async def load_for_revocation(self, user_id: UUID, session_id: UUID) -> Session | None: ...

    @abstractmethod
    async def save(self, session: Session) -> None: ...

    @abstractmethod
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
    ) -> Session: ...

    @abstractmethod
    async def load_authentication_state(
        self,
        *,
        token_digest: str,
        session_id: UUID,
        lock_for_mutation: bool = False,
    ) -> SessionAuthenticationState | None: ...

    @abstractmethod
    async def rotate_csrf(self, session_id: UUID, csrf_digest: str) -> None: ...

    @abstractmethod
    async def logout_all(self, user_id: UUID, now: datetime) -> int: ...

    @abstractmethod
    async def revoke_user_sessions(self, user_id: UUID, now: datetime) -> None: ...

    @abstractmethod
    async def list_sessions(
        self,
        user_id: UUID,
        current_session_id: UUID,
        now: datetime,
        *,
        limit: int = 50,
        before: tuple[datetime, UUID] | None = None,
        current: bool | None = None,
    ) -> tuple[Session, ...]: ...
