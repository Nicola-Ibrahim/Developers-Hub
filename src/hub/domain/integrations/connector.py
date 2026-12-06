"""A project-owned authorization connection to an external provider account."""

from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.integrations.provider import Provider


@dataclass(frozen=True, slots=True)
class Connector:
    id: UUID
    project_id: UUID
    provider: Provider
    external_account_id: str
    credential_reference: str
    connected_by: UUID

    def __post_init__(self) -> None:
        if not self.external_account_id.strip() or not self.credential_reference.strip():
            raise DomainError("Connector account and credential reference are required.")
