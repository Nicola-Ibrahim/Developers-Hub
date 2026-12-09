"""Identity account persistence operations used by account use cases."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from identity.domain.aggregates.login_throttle import LoginThrottle
from identity.domain.aggregates.user import User
from identity.domain.records import (
    AccountCredentials,
    AccountProfile,
    AccountSessionDetails,
    LoginAttemptState,
    SecurityActivity,
)
from identity.domain.value_objects.password import Password


class UserRepository(ABC):
    @abstractmethod
    async def load_profile(self, user_id: UUID) -> AccountProfile | None: ...

    @abstractmethod
    async def update_profile(
        self, *, user_id: UUID, display_name: str | None, now: datetime
    ) -> AccountProfile | None: ...

    @abstractmethod
    async def list_security_history(
        self,
        user_id: UUID,
        *,
        limit: int,
        before: tuple[datetime, UUID] | None = None,
        action: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> tuple[SecurityActivity, ...]: ...

    @abstractmethod
    async def issue_password_setup(
        self,
        *,
        user_id: UUID,
        digest: str,
        expires_at: datetime,
        actor_id: UUID,
        now: datetime,
    ) -> None: ...

    @abstractmethod
    async def find_login_account(self, user_name: str) -> AccountCredentials | None: ...

    @abstractmethod
    async def load_login_attempt_state(
        self,
        *,
        user_name: str,
        username_digest: str,
        now: datetime,
    ) -> LoginAttemptState: ...

    @abstractmethod
    async def save_login_throttle(self, throttle: LoginThrottle) -> None: ...

    @abstractmethod
    async def record_login_rejected(self, user_id: UUID | None, now: datetime) -> None: ...

    @abstractmethod
    async def replace_login_password_hash(
        self, *, user_id: UUID, expected_version: int, password_hash: str
    ) -> bool: ...

    @abstractmethod
    async def load_session_account(
        self, user_id: UUID, *, lock_for_update: bool = False, shared_lock: bool = False
    ) -> AccountSessionDetails | None: ...

    @abstractmethod
    async def change_password(
        self,
        *,
        account: User,
        expected_version: int,
        password_hash: str,
        now: datetime,
    ) -> bool: ...

    @abstractmethod
    async def create_user(
        self, user: User, password_hash: str, actor_id: UUID | None, now: datetime
    ) -> UUID: ...

    @abstractmethod
    async def load_user_for_status_change(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def save_user_status(self, *, actor_id: UUID, user: User, now: datetime) -> None: ...

    @abstractmethod
    async def consume_password_setup(
        self, *, digest: str, password: Password, password_hash: str, now: datetime
    ) -> UUID | None: ...
