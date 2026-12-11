"""Application persistence and provider ports for repository integrations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.integrations.access import RepositoryAccess
from hub.domain.integrations.integration import ProviderIntegration
from hub.domain.integrations.repository import Repository


@dataclass(frozen=True, slots=True)
class ProviderCredential:
    access_token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class RepositoryProviderAccess:
    slug: str
    access_token: str = field(repr=False)


class GitHubRepository(BaseModel):
    """Validated repository information returned by GitHub's API."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    private: bool


class ProviderCredentialCipher(ABC):
    @property
    @abstractmethod
    def key_id(self) -> str: ...

    @abstractmethod
    def encrypt(self, connector_id: UUID, access_token: str) -> bytes: ...

    @abstractmethod
    def decrypt(self, connector_id: UUID, ciphertext: bytes, key_id: str) -> str: ...


class IntegrationRepository(ABC):
    @abstractmethod
    async def connect_provider(
        self, *, integration: ProviderIntegration, access_token: str, now: datetime
    ) -> None: ...

    @abstractmethod
    async def disconnect_provider(self, *, project_id: UUID, connector_id: UUID) -> None: ...

    @abstractmethod
    async def get_provider_credential(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ProviderCredential: ...

    @abstractmethod
    async def connect_repository(self, repository: Repository) -> None: ...

    @abstractmethod
    async def disconnect_repository(self, *, project_id: UUID, repository_id: UUID) -> None: ...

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
    async def get_repository_provider_access(
        self, *, project_id: UUID, repository_id: UUID
    ) -> RepositoryProviderAccess: ...


class GitHubProvider(ABC):
    @abstractmethod
    async def account(self, access_token: str) -> str: ...

    @abstractmethod
    async def list_repositories(self, access_token: str) -> tuple[GitHubRepository, ...]: ...

    @abstractmethod
    async def list_workflows(
        self, access_token: str, repository: str
    ) -> tuple[GitHubWorkflow, ...]: ...

    @abstractmethod
    async def list_workflow_runs(
        self, access_token: str, repository: str, workflow_id: str | None
    ) -> tuple[GitHubWorkflowRun, ...]: ...

    @abstractmethod
    async def get_workflow_run(
        self, access_token: str, repository: str, run_id: str
    ) -> GitHubWorkflowRun: ...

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
    ) -> tuple[GitHubDeployment, ...]: ...

    @abstractmethod
    async def get_deployment(
        self, access_token: str, repository: str, deployment_id: str
    ) -> GitHubDeployment: ...


if TYPE_CHECKING:
    from hub.application.interfaces.delivery import (
        GitHubDeployment,
        GitHubWorkflow,
        GitHubWorkflowRun,
    )
