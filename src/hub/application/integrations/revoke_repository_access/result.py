from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RepositoryAccessRevoked:
    project_id: UUID
    repository_id: UUID
    user_id: UUID
