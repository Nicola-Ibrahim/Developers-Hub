"""Unique environment name inside a registered project."""

import re
from dataclasses import dataclass

from devops_platform.domain.errors import DomainError

_NAME = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


@dataclass(frozen=True, slots=True)
class EnvironmentName:
    value: str

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.value):
            raise DomainError("Environment name is invalid.")
