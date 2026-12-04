"""Canonical identifier used for approved catalog entries."""

import re
from dataclasses import dataclass

from devops_platform.domain.errors import DomainError

_IDENTIFIER = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


@dataclass(frozen=True, slots=True)
class CatalogIdentifier:
    value: str

    def __post_init__(self) -> None:
        if not _IDENTIFIER.fullmatch(self.value):
            raise DomainError("Catalog identifier is invalid.")
