"""Project-owned authorization connections to source-control providers."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from hub.domain.errors import DomainError


class Provider(StrEnum):
    GITHUB = "github"


@dataclass(frozen=True, slots=True)
class ProviderIntegration:
    id: UUID
    project_id: UUID
    provider: Provider
    external_account_id: str
    connected_by: UUID

    def __post_init__(self) -> None:
        if not self.external_account_id.strip():
            raise DomainError("Provider integration account identity is required.")
