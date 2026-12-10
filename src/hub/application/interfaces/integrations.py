"""Provider and repository access boundaries for Hub integrations."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.integrations.access import RepositoryAccess
from hub.domain.integrations.integration import ProviderIntegration
from hub.domain.integrations.repository import Repository


@dataclass(frozen=True, slots=True)
class ProviderIntegrationCredential:
    integration: ProviderIntegration
    access_token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class RepositoryProviderAccess:
    slug: str
    credential: ProviderIntegrationCredential


class AvailableRepositoryProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    private: bool


class ProviderIntegrationProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime


class RepositoryProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str


class RepositoryMemberProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    user_id: UUID
    role: str


class IntegrationRepository(ABC):
    @abstractmethod
    async def connect_provider(
        self, *, integration: ProviderIntegration, access_token: str, now: datetime
    ) -> ProviderIntegrationProjection: ...

    @abstractmethod
    async def disconnect_provider(self, *, project_id: UUID, connector_id: UUID) -> None: ...

    @abstractmethod
    async def list_provider_integrations(
        self, *, project_id: UUID
    ) -> tuple[ProviderIntegrationProjection, ...]: ...

    @abstractmethod
    async def get_provider_integration_credential(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ProviderIntegrationCredential: ...

    @abstractmethod
    async def connect_repository(self, repository: Repository) -> RepositoryProjection: ...

    @abstractmethod
    async def disconnect_repository(self, *, project_id: UUID, repository_id: UUID) -> None: ...

    @abstractmethod
    async def get_repository(
        self, *, project_id: UUID, repository_id: UUID
    ) -> RepositoryProjection | None: ...

    @abstractmethod
    async def list_repositories(
        self,
        *,
        project_id: UUID,
        user_id: UUID,
        visibility: Literal["all", "assigned"],
    ) -> tuple[RepositoryProjection, ...]: ...

    @abstractmethod
    async def grant_repository_access(
        self, *, project_id: UUID, access: RepositoryAccess
    ) -> None: ...

    @abstractmethod
    async def project_member_exists(self, *, project_id: UUID, user_id: UUID) -> bool: ...

    @abstractmethod
    async def revoke_repository_access(
        self, *, project_id: UUID, repository_id: UUID, user_id: UUID
    ) -> None: ...

    @abstractmethod
    async def list_repository_members(
        self, *, project_id: UUID, repository_id: UUID
    ) -> tuple[RepositoryMemberProjection, ...]: ...

    @abstractmethod
    async def repository_for_project(
        self, *, project_id: UUID, repository_id: UUID
    ) -> tuple[RepositoryProjection, ProviderIntegrationCredential]: ...


class GitHubProvider(ABC):
    @abstractmethod
    async def account(self, access_token: str) -> str: ...

    @abstractmethod
    async def list_repositories(
        self, access_token: str
    ) -> tuple[AvailableRepositoryProjection, ...]: ...

    @abstractmethod
    async def list_workflows(
        self, access_token: str, repository: str
    ) -> tuple[dict[str, object], ...]: ...

    @abstractmethod
    async def list_workflow_runs(
        self, access_token: str, repository: str, workflow_id: str | None
    ) -> tuple[dict[str, object], ...]: ...

    @abstractmethod
    async def get_workflow_run(
        self, access_token: str, repository: str, run_id: str
    ) -> dict[str, object]: ...

    @abstractmethod
    async def get_workflow_logs(
        self, access_token: str, repository: str, run_id: str
    ) -> tuple[tuple[str, str], ...]: ...

    @abstractmethod
    async def trigger_workflow(
        self,
        access_token: str,
        repository: str,
        workflow_id: str,
        branch: str,
        inputs: dict[str, str],
    ) -> None: ...

    @abstractmethod
    async def retry_workflow(self, access_token: str, repository: str, run_id: str) -> None: ...

    @abstractmethod
    async def cancel_workflow(self, access_token: str, repository: str, run_id: str) -> None: ...

    @abstractmethod
    async def list_deployments(
        self, access_token: str, repository: str
    ) -> tuple[dict[str, object], ...]: ...

    @abstractmethod
    async def get_deployment(
        self, access_token: str, repository: str, deployment_id: str
    ) -> dict[str, object]: ...
