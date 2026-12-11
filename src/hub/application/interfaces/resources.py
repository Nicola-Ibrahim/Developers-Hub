"""Application contracts grouped by capability."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from hub.domain.resources.capacity import Capacity, ResourceAdmission
from hub.domain.resources.idempotency import IdempotencyKey
from hub.domain.resources.operation import ResourceOperation
from hub.domain.resources.resource import Resource


@dataclass(frozen=True)
class ResourceConnectionSecret:
    resource_id: UUID
    host: str
    port: int
    ciphertext: bytes = field(repr=False)
    key_id: str


class ResourceRepository(ABC):
    """Resource aggregate persistence used by application use cases and queries."""

    @abstractmethod
    async def initialize_project_quota(self, project_id: UUID, capacity: Capacity) -> None: ...

    @abstractmethod
    async def replay_request(
        self, *, project_id: UUID, actor_id: UUID, key: IdempotencyKey, request_hash: str
    ) -> ResourceOperation | None: ...

    @abstractmethod
    async def lock_admission(
        self,
        *,
        project_id: UUID,
        actor_id: UUID,
        resource: Resource,
        key: IdempotencyKey,
        request_hash: str,
    ) -> ResourceAdmission | ResourceOperation: ...

    @abstractmethod
    async def accept_database_request(
        self,
        *,
        actor_id: UUID,
        resource: Resource,
        operation: ResourceOperation,
        key: IdempotencyKey,
        request_hash: str,
    ) -> ResourceOperation: ...

    @abstractmethod
    async def get_for_update(self, *, resource_id: UUID, shared_lock: bool = False) -> Resource: ...

    @abstractmethod
    async def current_time(self) -> datetime: ...

    @abstractmethod
    async def save_renewal(self, resource: Resource) -> None: ...

    @abstractmethod
    async def load_deletion_operation(
        self, *, resource_id: UUID, resource_generation: int
    ) -> ResourceOperation | None: ...

    @abstractmethod
    async def save_deletion(
        self, resource: Resource, operation: ResourceOperation, *, reason: str
    ) -> ResourceOperation: ...

    @abstractmethod
    async def connection(self, *, resource_id: UUID) -> ResourceConnectionSecret: ...
