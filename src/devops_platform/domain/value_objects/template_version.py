"""Semantic version assigned to an application template."""

import re
from dataclasses import dataclass

from devops_platform.domain.errors import DomainError

_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")


@dataclass(frozen=True, slots=True)
class TemplateVersion:
    value: str

    def __post_init__(self) -> None:
        if not _VERSION.fullmatch(self.value):
            raise DomainError("Template version is invalid.")
