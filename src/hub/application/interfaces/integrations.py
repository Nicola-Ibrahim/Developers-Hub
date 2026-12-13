"""Application persistence and provider ports for repository integrations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.delivery.source_revision import SourceRevision
from hub.domain.integrations.access import RepositoryAccess
from hub.domain.integrations.integration import ProviderIntegration
from hub.domain.integrations.repository import Repository


@dataclass(frozen=True, slots=True)
class ProviderCredential:
    access_token: str | None = field(default=None, repr=False)
    installation_id: int | None = None

    def __post_init__(self) -> None:
        if (self.access_token is None) == (self.installation_id is None):
            raise ValueError("Exactly one provider credential mode is required.")
        if self.access_token is not None and (
            not isinstance(self.access_token, str) or not self.access_token
        ):
            raise ValueError("Provider access token is invalid.")
        if self.installation_id is not None and (
            isinstance(self.installation_id, bool)
            or not isinstance(self.installation_id, int)
            or self.installation_id < 1
            or self.installation_id > 9_223_372_036_854_775_807
        ):
            raise ValueError("GitHub App installation identity is invalid.")


@dataclass(frozen=True, slots=True)
class RepositoryProviderAccess:
    slug: str
    credential: ProviderCredential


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
    def encrypt(self, connector_id: UUID, credential: ProviderCredential) -> bytes: ...

    @abstractmethod
    def decrypt(self, connector_id: UUID, ciphertext: bytes, key_id: str) -> ProviderCredential: ...


class ProviderCredentialError(Exception):
    """Safe technical failure raised when connector credentials cannot be protected."""

    def __init__(
        self,
        code: Literal[
            "connector_credential_invalid",
            "connector_credential_unavailable",
            "credential_encryption_unavailable",
        ],
    ) -> None:
        if code not in {
            "connector_credential_invalid",
            "connector_credential_unavailable",
            "credential_encryption_unavailable",
        }:
            raise ValueError("Provider credential error code is invalid.")
        super().__init__(code)
        self.code = code


class IntegrationRepository(ABC):
    @abstractmethod
    async def connect_provider(
        self, *, integration: ProviderIntegration, credential: ProviderCredential, now: datetime
    ) -> bool: ...

    @abstractmethod
    async def get_provider_integration_by_account(
        self, *, project_id: UUID, provider: str, external_account_id: str
    ) -> ProviderIntegration | None: ...

    @abstractmethod
    async def disconnect_provider(self, integration: ProviderIntegration) -> bool: ...

    @abstractmethod
    async def get_provider_credential(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ProviderCredential | None: ...

    @abstractmethod
    async def get_provider_integration(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ProviderIntegration | None: ...

    @abstractmethod
    async def list_repositories_for_connector(
        self, *, project_id: UUID, connector_id: UUID
    ) -> tuple[Repository, ...]: ...

    @abstractmethod
    async def connect_repository(self, repository: Repository) -> bool: ...

    @abstractmethod
    async def get_repository_state(
        self, *, project_id: UUID, repository_id: UUID
    ) -> Repository | None: ...

    @abstractmethod
    async def get_repository_by_provider_id(
        self, *, project_id: UUID, connector_id: UUID, provider_repository_id: str
    ) -> Repository | None: ...

    @abstractmethod
    async def connected_provider_repository_ids(
        self, *, project_id: UUID, connector_id: UUID
    ) -> frozenset[str]: ...

    @abstractmethod
    async def find_repositories_by_provider_id(
        self, *, provider_repository_id: str
    ) -> tuple[Repository, ...]: ...

    @abstractmethod
    async def save_repository(self, repository: Repository) -> bool: ...

    @abstractmethod
    async def revoke_all_repository_access(
        self, *, project_id: UUID, repository_id: UUID
    ) -> None: ...

    @abstractmethod
    async def grant_repository_access(self, access: RepositoryAccess) -> None: ...

    @abstractmethod
    async def revoke_repository_access(
        self, *, project_id: UUID, repository_id: UUID, user_id: UUID
    ) -> None: ...


class GitHubProvider(ABC):
    @abstractmethod
    async def account(self, credential: ProviderCredential) -> str: ...

    @abstractmethod
    async def installation_account(self, installation_id: int) -> str: ...

    @abstractmethod
    async def list_repositories(
        self, credential: ProviderCredential
    ) -> tuple[GitHubRepository, ...]: ...

    @abstractmethod
    async def list_branches(
        self, credential: ProviderCredential, repository: str
    ) -> tuple[GitHubBranch, ...]: ...

    @abstractmethod
    async def list_pull_requests(
        self, credential: ProviderCredential, repository: str, state: str
    ) -> tuple[GitHubPullRequest, ...]: ...

    @abstractmethod
    async def get_pull_request(
        self, credential: ProviderCredential, repository: str, number: int
    ) -> GitHubPullRequest: ...

    @abstractmethod
    async def resolve_commit(
        self, credential: ProviderCredential, repository: str, ref: str
    ) -> GitHubCommit: ...

    @abstractmethod
    async def list_workflows(
        self, credential: ProviderCredential, repository: str
    ) -> tuple[GitHubWorkflow, ...]: ...

    @abstractmethod
    async def list_workflow_runs(
        self, credential: ProviderCredential, repository: str, workflow_id: str | None
    ) -> tuple[GitHubWorkflowRun, ...]: ...

    @abstractmethod
    async def get_workflow_run(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> GitHubWorkflowRun: ...

    @abstractmethod
    async def get_workflow_logs(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> tuple[tuple[str, str], ...]: ...

    @abstractmethod
    async def trigger_workflow(
        self,
        credential: ProviderCredential,
        repository: str,
        workflow_id: str,
        branch: str,
        inputs: dict[str, str],
    ) -> None: ...

    @abstractmethod
    async def retry_workflow(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> None: ...

    @abstractmethod
    async def cancel_workflow(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> None: ...

    @abstractmethod
    async def list_deployments(
        self, credential: ProviderCredential, repository: str
    ) -> tuple[GitHubDeployment, ...]: ...

    @abstractmethod
    async def get_deployment(
        self, credential: ProviderCredential, repository: str, deployment_id: str
    ) -> GitHubDeployment: ...

    @abstractmethod
    async def get_source_archive(
        self, credential: ProviderCredential, repository: str, revision: SourceRevision
    ) -> GitHubSourceArchive: ...


if TYPE_CHECKING:
    from hub.application.interfaces.delivery import (
        GitHubBranch,
        GitHubCommit,
        GitHubDeployment,
        GitHubPullRequest,
        GitHubSourceArchive,
        GitHubWorkflow,
        GitHubWorkflowRun,
    )
