"""A project-owned source-code repository linked through an integration."""

import re
from dataclasses import dataclass, replace
from urllib.parse import urlsplit
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.integrations.access import RepositoryAccess, RepositoryRole
from hub.domain.integrations.integration import Provider
from hub.domain.projects.membership import ProjectMembership

_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")


@dataclass(frozen=True, slots=True)
class RepositorySlug:
    value: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.value, str)
            or not _REPOSITORY.fullmatch(self.value)
            or ".." in self.value
        ):
            raise DomainError("Repository identity is invalid.")
        object.__setattr__(self, "value", self.value.casefold())

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Repository:
    id: UUID
    project_id: UUID
    integration_id: UUID
    provider: Provider
    provider_repository_id: str
    slug: RepositorySlug
    web_url: str
    default_branch: str
    connected: bool = True

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, UUID)
            or not isinstance(self.project_id, UUID)
            or not isinstance(self.integration_id, UUID)
        ):
            raise DomainError("Repository identities must be UUIDs.")
        if not isinstance(self.provider, Provider):
            raise DomainError("Repository provider is unsupported.")
        if not isinstance(self.slug, RepositorySlug):
            raise DomainError("Repository slug is invalid.")
        if not isinstance(self.connected, bool):
            raise DomainError("Repository lifecycle state is invalid.")
        if (
            not isinstance(self.provider_repository_id, str)
            or not self.provider_repository_id.strip()
            or len(self.provider_repository_id) > 255
            or self.provider_repository_id != self.provider_repository_id.strip()
            or any(
                character.isspace() or ord(character) < 32 or ord(character) == 127
                for character in self.provider_repository_id
            )
        ):
            raise DomainError("Provider repository identity is required.")
        if not isinstance(self.web_url, str):
            raise DomainError("Repository URL must be an absolute HTTPS URL.")
        try:
            url = urlsplit(self.web_url)
            hostname = url.hostname
            port = url.port
        except ValueError as error:
            raise DomainError("Repository URL must be a valid absolute HTTPS URL.") from error
        if (
            url.scheme != "https"
            or not hostname
            or url.username is not None
            or url.password is not None
            or port is not None
            or url.query
            or url.fragment
            or len(self.web_url) > 500
        ):
            raise DomainError("Repository URL must be an absolute HTTPS URL without credentials.")
        if self.provider is Provider.GITHUB and hostname.casefold() != "github.com":
            raise DomainError("GitHub repositories must use the GitHub host.")
        if self.provider is Provider.GITHUB and url.path.strip("/").casefold() != self.slug.value:
            raise DomainError("Repository URL must identify the repository slug.")
        if (
            not isinstance(self.default_branch, str)
            or not self.default_branch.strip()
            or len(self.default_branch) > 255
        ):
            raise DomainError("Repository default branch is invalid.")

    def disconnect(self) -> "Repository":
        if not self.connected:
            return self
        return replace(self, connected=False)

    def reconnect(self, latest: "Repository") -> "Repository":
        if self.connected:
            raise DomainError("Only a disconnected repository can be reconnected.")
        if (
            not isinstance(latest, Repository)
            or not latest.connected
            or self.project_id != latest.project_id
            or self.integration_id != latest.integration_id
            or self.provider is not latest.provider
            or self.provider_repository_id != latest.provider_repository_id
        ):
            raise DomainError("Repository ownership cannot change during reconnection.")
        return replace(latest, id=self.id)

    def grant_access(
        self, *, membership: ProjectMembership, role: RepositoryRole
    ) -> RepositoryAccess:
        if not isinstance(membership, ProjectMembership):
            raise DomainError("Repository access requires a valid project membership.")
        if not self.connected:
            raise DomainError("Repository access cannot be granted to a disconnected repository.")
        if membership.project_id != self.project_id:
            raise DomainError("Repository access requires membership in the owning project.")
        if not isinstance(role, RepositoryRole):
            raise DomainError("Repository role is invalid.")
        return RepositoryAccess(self.project_id, self.id, membership.user_id, role)
