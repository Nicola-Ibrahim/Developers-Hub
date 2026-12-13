"""Project-owned authorization connections to source-control providers."""

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from hub.domain.errors import DomainError

if TYPE_CHECKING:
    from hub.domain.integrations.repository import Repository


class Provider(StrEnum):
    GITHUB = "github"


@dataclass(frozen=True, slots=True)
class ProviderIntegration:
    id: UUID
    project_id: UUID
    provider: Provider
    external_account_id: str
    connected_by: UUID
    connected: bool = True

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, UUID)
            or not isinstance(self.project_id, UUID)
            or not isinstance(self.connected_by, UUID)
        ):
            raise DomainError("Provider integration identities must be UUIDs.")
        if not isinstance(self.provider, Provider):
            raise DomainError("Provider integration type is unsupported.")
        if not isinstance(self.connected, bool):
            raise DomainError("Provider integration lifecycle state is invalid.")
        if (
            not isinstance(self.external_account_id, str)
            or not self.external_account_id.strip()
            or self.external_account_id != self.external_account_id.strip()
            or len(self.external_account_id) > 255
        ):
            raise DomainError("Provider integration account identity is required.")

    def disconnect(self) -> "ProviderIntegration":
        if not self.connected:
            return self
        return replace(self, connected=False)

    def reconnect(self, *, connected_by: UUID) -> "ProviderIntegration":
        if self.connected or not isinstance(connected_by, UUID):
            raise DomainError("Only a disconnected provider integration can be reconnected.")
        return replace(self, connected=True, connected_by=connected_by)

    def connect_repository(
        self,
        *,
        repository_id: UUID,
        provider_repository_id: str,
        slug: str,
        web_url: str,
        default_branch: str,
    ) -> "Repository":
        from hub.domain.integrations.repository import Repository, RepositorySlug

        if not self.connected:
            raise DomainError("A repository cannot be connected through a disconnected provider.")

        return Repository(
            id=repository_id,
            project_id=self.project_id,
            integration_id=self.id,
            provider=self.provider,
            provider_repository_id=provider_repository_id,
            slug=RepositorySlug(slug),
            web_url=web_url,
            default_branch=default_branch,
        )
