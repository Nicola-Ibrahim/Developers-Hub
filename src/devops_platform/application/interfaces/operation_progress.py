"""Application boundary for reading committed operation progress snapshots."""

from abc import ABC, abstractmethod
from uuid import UUID

from devops_platform.application.resource_management.read_models import OperationDetails
from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.result import Result


class OperationProgressReader(ABC):
    """Read an authorized, committed operation snapshot for the HTTP stream."""

    @abstractmethod
    async def read(
        self,
        access: AccessContext | BrowserTargetAccess,
        operation_id: UUID,
    ) -> Result[OperationDetails]: ...
