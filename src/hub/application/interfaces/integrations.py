"""Provider and repository access boundaries for Platform integrations."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from hub.domain.integrations.connected_repository import ConnectedRepository
from hub.domain.integrations.connector import Connector
from hub.domain.integrations.repository_access import RepositoryAccess


@dataclass(frozen=True, slots=True)
class ConnectorCredential:
    connector: Connector
    access_token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class RepositoryProviderAccess:
    slug: str
    credential: ConnectorCredential


@dataclass(frozen=True, slots=True)
class AvailableRepository:
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    private: bool


@dataclass(frozen=True, slots=True)
class ConnectorDetails:
    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime


@dataclass(frozen=True, slots=True)
class RepositoryDetails:
    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str


@dataclass(frozen=True, slots=True)
class RepositoryMember:
    user_id: UUID
    role: str


class IntegrationRepository(ABC):
    @abstractmethod
    async def connect_provider(
        self, *, connector: Connector, access_token: str, now: datetime
    ) -> ConnectorDetails: ...

    @abstractmethod
    async def disconnect_provider(self, *, project_id: UUID, connector_id: UUID) -> None: ...

    @abstractmethod
    async def list_connectors(self, *, project_id: UUID) -> tuple[ConnectorDetails, ...]: ...

    @abstractmethod
    async def get_connector_credential(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ConnectorCredential: ...

    @abstractmethod
    async def connect_repository(self, repository: ConnectedRepository) -> RepositoryDetails: ...

    @abstractmethod
    async def disconnect_repository(self, *, project_id: UUID, repository_id: UUID) -> None: ...

    @abstractmethod
    async def get_repository(
        self, *, project_id: UUID, repository_id: UUID
    ) -> RepositoryDetails | None: ...

    @abstractmethod
    async def list_repositories(
        self,
        *,
        project_id: UUID,
        user_id: UUID,
        visibility: Literal["all", "assigned"],
    ) -> tuple[RepositoryDetails, ...]: ...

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
    ) -> tuple[RepositoryMember, ...]: ...

    @abstractmethod
    async def repository_for_project(
        self, *, project_id: UUID, repository_id: UUID
    ) -> tuple[RepositoryDetails, ConnectorCredential]: ...


class GitHubProvider(ABC):
    @abstractmethod
    async def account(self, access_token: str) -> str: ...

    @abstractmethod
    async def list_repositories(self, access_token: str) -> tuple[AvailableRepository, ...]: ...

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
