from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RepositoryDisconnected:
    project_id: UUID
    repository_id: UUID
