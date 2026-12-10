"""Hub integration for atomically deactivating project administrators."""

from abc import ABC, abstractmethod
from uuid import UUID


class IdentityProjectAccess(ABC):
    @abstractmethod
    async def allow_user_deactivation(self, user_id: UUID) -> bool: ...

    @abstractmethod
    async def demote_user_admin_memberships(self, user_id: UUID) -> None: ...
