"""DNS-compatible name assigned to a deployed application."""

import re
from dataclasses import dataclass

from devops_platform.domain.errors import DomainError

_APPLICATION_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


@dataclass(frozen=True, slots=True)
class ApplicationName:
    value: str

    def __post_init__(self) -> None:
        if not _APPLICATION_NAME.fullmatch(self.value):
            raise DomainError("Application name is invalid.")
