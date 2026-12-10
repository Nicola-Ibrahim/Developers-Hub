"""Repository-level participant roles."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from hub.domain.errors import DomainError


class RepositoryRole(StrEnum):
    EDITOR = "editor"
    VIEWER = "viewer"

    @classmethod
    def parse(cls, value: str) -> "RepositoryRole":
        try:
            return cls(value)
        except ValueError as error:
            raise DomainError("Repository role must be editor or viewer.") from error


@dataclass(frozen=True, slots=True)
class RepositoryAccess:
    repository_id: UUID
    user_id: UUID
    role: RepositoryRole
