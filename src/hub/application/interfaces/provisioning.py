"""Durable resource execution and infrastructure provider contracts."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DatabaseCredentials:
    user: str
    database: str
    password: str = field(repr=False)
    administrator_password: str = field(repr=False)


@dataclass(frozen=True, slots=True)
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


@dataclass(frozen=True, slots=True)
class DatabaseEndpoint:
    host: str
    port: int


@dataclass(frozen=True, slots=True)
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
