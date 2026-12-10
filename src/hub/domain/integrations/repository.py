"""A project-owned source-code repository linked through an integration."""

import re
from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.integrations.integration import Provider

_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")


@dataclass(frozen=True, slots=True)
class RepositorySlug:
    value: str

    def __post_init__(self) -> None:
        if not _REPOSITORY.fullmatch(self.value) or ".." in self.value:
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

    def __post_init__(self) -> None:
        if not self.provider_repository_id.strip():
            raise DomainError("Provider repository identity is required.")
        if not self.web_url.startswith(("https://", "http://")):
            raise DomainError("Repository URL must be absolute HTTP(S).")
        if not self.default_branch.strip() or len(self.default_branch) > 255:
            raise DomainError("Repository default branch is invalid.")
