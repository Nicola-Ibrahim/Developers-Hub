"""Application boundary for reading committed operation progress snapshots."""

from abc import ABC, abstractmethod
from contextlib import AbstractAsyncContextManager
from uuid import UUID

from devops_platform.application.resource_management.read_models import OperationDetails
from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.result import Result


class OperationProgressSubscription(ABC):
    """Wake-up hints for operation state changes; persisted snapshots remain authoritative."""

    @abstractmethod
    async def wait(self, timeout: float) -> bool:
        """Return true for a hint and false when the recovery timeout expires."""


class OperationProgressReader(ABC):
    """Read an authorized, committed operation snapshot for the HTTP stream."""

    @abstractmethod
    async def read(
        self,
        access: AccessContext | BrowserTargetAccess,
        operation_id: UUID,
    ) -> Result[OperationDetails]: ...

    @abstractmethod
    def subscribe(
        self, operation_id: UUID
    ) -> AbstractAsyncContextManager[OperationProgressSubscription]: ...
