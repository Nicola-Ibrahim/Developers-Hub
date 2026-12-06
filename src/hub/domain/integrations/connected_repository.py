"""A repository selected from a project provider connector."""

from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.integrations.provider import Provider
from hub.domain.integrations.repository_slug import RepositorySlug


@dataclass(frozen=True, slots=True)
class ConnectedRepository:
    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: Provider
    provider_repository_id: str
    slug: RepositorySlug
    web_url: str
    default_branch: str

    def __post_init__(self) -> None:
        if not self.provider_repository_id.strip():
            raise DomainError("Provider repository identity is required.")
        if not self.web_url.startswith(("https://", "http://")):
            raise DomainError("Repository URL must be absolute HTTP(S).")
        if not self.default_branch.strip() or len(self.default_branch) > 255:
            raise DomainError("Repository default branch is invalid.")
