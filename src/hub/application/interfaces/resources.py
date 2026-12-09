"""Application contracts grouped by capability."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from hub.application.resource_management.read_models import (
    OperationDetails,
    ResourceDetails,
)
from hub.domain.resource_management.admission import ResourceAdmission
from hub.domain.resource_management.capacity import Capacity
from hub.domain.resource_management.idempotency_key import IdempotencyKey
from hub.domain.resource_management.operation import AcceptedResourceRequest
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.statuses import ResourceStatus

"""Resource lifecycle ports and private worker values."""


@dataclass(frozen=True)
class DatabaseCredentials:
    user: str
    database: str
    password: str = field(repr=False)
    administrator_password: str = field(repr=False)


@dataclass(frozen=True)
class ProvisioningJob:
    operation_id: UUID
    resource_id: UUID
    installation_id: UUID
    generation: int
    claim_token: UUID
    action: str
    cpu_millis: int
    memory_bytes: int
    credentials: DatabaseCredentials = field(repr=False)


@dataclass(frozen=True)
class DatabaseEndpoint:
    host: str
    port: int


@dataclass(frozen=True)
class DeletionObservation:
    absent: bool
    observed_owned_object: bool


class ProviderFailure(Exception):
    def __init__(self, code: str = "provider_unavailable", uncertain: bool = True) -> None:
        super().__init__(code)
        self.code = code
        self.uncertain = uncertain


class LocalDatabaseProvider(ABC):
    @abstractmethod
    async def provision(self, job: ProvisioningJob) -> DatabaseEndpoint: ...
    @abstractmethod
    async def delete(self, job: ProvisioningJob) -> DeletionObservation: ...
    @abstractmethod
    async def inspect(self, job: ProvisioningJob) -> DatabaseEndpoint | None: ...
    @abstractmethod
    async def discover(self, installation_id: UUID) -> tuple[UUID, ...]: ...


class ResourceCredentialCipher(ABC):
    @abstractmethod
    def encrypt(self, resource_id: UUID, credentials: DatabaseCredentials) -> bytes: ...
    @abstractmethod
    def decrypt(self, resource_id: UUID, ciphertext: bytes, key_id: str) -> DatabaseCredentials: ...


class RequestFingerprint(ABC):
    @abstractmethod
    def for_value(self, value: object) -> str: ...


class ProvisioningQueue(ABC):
    @abstractmethod
    async def claim(self, operation_id: UUID | None = None) -> ProvisioningJob | None: ...
    @abstractmethod
    async def recoverable_operation_ids(self, limit: int = 100) -> tuple[tuple[UUID, int], ...]: ...
    @abstractmethod
    async def heartbeat(self, job: ProvisioningJob) -> bool: ...
    @abstractmethod
    async def ready(self, job: ProvisioningJob, endpoint: DatabaseEndpoint) -> None: ...
    @abstractmethod
    async def deleted(self, job: ProvisioningJob, observation: DeletionObservation) -> None: ...
    @abstractmethod
    async def failed(self, job: ProvisioningJob, error: ProviderFailure) -> None: ...
    @abstractmethod
    async def sweep(self) -> None: ...
    @abstractmethod
    async def should_execute(self, job: ProvisioningJob) -> bool: ...
    @abstractmethod
    async def reconcile(self, resource_ids: tuple[UUID, ...]) -> None: ...


"""Application contract and projections for the resource aggregate repository."""


@dataclass(frozen=True)
class ResourceSnapshot:
    id: UUID
    project_id: UUID
    environment_id: UUID | None
    owner_id: UUID
    display_name: str
    template_id: str
    target_id: str
    size_id: str
    desired_state: str
    status: str
    revision: int
    created_at: datetime
    expires_at: datetime
    failure_code: str | None


@dataclass(frozen=True)
class ResourceConnectionSecret:
    resource_id: UUID
    host: str
    port: int
    ciphertext: bytes = field(repr=False)
    key_id: str


@dataclass(frozen=True)
class ResourceActivity:
    id: UUID
    actor_id: UUID | None
    resource_id: UUID
    operation_id: UUID
    action: str
    created_at: datetime


class ResourceRepository(ABC):
    """Resource aggregate persistence used by application use cases and queries."""

    @abstractmethod
    async def initialize_project_quota(self, project_id: UUID, capacity: Capacity) -> None: ...

    @abstractmethod
    async def replay_request(
        self, *, project_id: UUID, actor_id: UUID, key: IdempotencyKey, request_hash: str
    ) -> AcceptedResourceRequest | None: ...

    @abstractmethod
    async def lock_admission(
        self,
        *,
        project_id: UUID,
        actor_id: UUID,
        lifecycle: ResourceLifecycle,
        key: IdempotencyKey,
        request_hash: str,
    ) -> ResourceAdmission | AcceptedResourceRequest: ...

    @abstractmethod
    async def accept_database_request(
        self,
        *,
        project_id: UUID,
        actor_id: UUID,
        lifecycle: ResourceLifecycle,
        admission: ResourceAdmission,
        key: IdempotencyKey,
        request_hash: str,
    ) -> AcceptedResourceRequest: ...

    @abstractmethod
    async def load_lifecycle_for_update(
        self, *, project_id: UUID, resource_id: UUID, shared_lock: bool = False
    ) -> ResourceLifecycle: ...

    @abstractmethod
    async def current_time(self) -> datetime: ...

    @abstractmethod
    async def save_renewal(
        self, lifecycle: ResourceLifecycle, *, actor_id: UUID, now: datetime
    ) -> ResourceSnapshot: ...

    @abstractmethod
    async def save_deletion(
        self, lifecycle: ResourceLifecycle, *, actor_id: UUID, now: datetime
    ) -> AcceptedResourceRequest: ...

    @abstractmethod
    async def connection(
        self, *, project_id: UUID, actor_id: UUID, resource_id: UUID, now: datetime
    ) -> ResourceConnectionSecret: ...

    @abstractmethod
    async def activity(
        self,
        project_id: UUID,
        limit: int,
        *,
        after: tuple[datetime, UUID] | None = None,
        event_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> tuple[ResourceActivity, ...]: ...

    @abstractmethod
    async def list_resources(
        self,
        project_id: UUID,
        after: UUID | None,
        limit: int,
        *,
        status: ResourceStatus | None = None,
    ) -> tuple[ResourceDetails, ...]: ...

    @abstractmethod
    async def find_resource(
        self, project_id: UUID, resource_id: UUID
    ) -> ResourceDetails | None: ...

    @abstractmethod
    async def find_operation(
        self, project_id: UUID, operation_id: UUID
    ) -> OperationDetails | None: ...
