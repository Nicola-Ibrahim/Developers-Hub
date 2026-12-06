"""A deployment record reported by an external provider."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from hub.domain.errors import DomainError


@dataclass(frozen=True, slots=True)
class Deployment:
    id: UUID
    repository_id: UUID
    provider_deployment_id: str
    environment: str
    state: str
    ref: str
    commit_sha: str
    web_url: str | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if not self.provider_deployment_id or not self.environment or not self.state:
            raise DomainError("External deployment identity, environment and state are required.")
