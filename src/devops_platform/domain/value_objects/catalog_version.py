"""Major version identifier used by the PostgreSQL resource catalog."""

import re
from dataclasses import dataclass

from devops_platform.domain.errors import DomainError

_VERSION = re.compile(r"[0-9]{1,2}\Z")


@dataclass(frozen=True, slots=True)
class CatalogVersion:
    value: str

    def __post_init__(self) -> None:
        if not _VERSION.fullmatch(self.value):
            raise DomainError("Catalog version is invalid.")
