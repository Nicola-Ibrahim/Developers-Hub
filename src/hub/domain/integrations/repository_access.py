"""A project participant's role on one connected repository."""

from dataclasses import dataclass
from uuid import UUID

from hub.domain.integrations.repository_role import RepositoryRole


@dataclass(frozen=True, slots=True)
class RepositoryAccess:
    repository_id: UUID
    user_id: UUID
    role: RepositoryRole
