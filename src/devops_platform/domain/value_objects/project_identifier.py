"""Name assigned to a project or owning team."""

import re
from dataclasses import dataclass

from devops_platform.domain.errors import DomainError

_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


@dataclass(frozen=True, slots=True)
class ProjectIdentifier:
    value: str

    def __post_init__(self) -> None:
        if not _IDENTIFIER.fullmatch(self.value):
            raise DomainError("Project or team identifier is invalid.")
