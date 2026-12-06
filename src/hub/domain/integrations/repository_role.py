"""Capabilities assigned to a project participant for one repository."""

from enum import StrEnum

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
