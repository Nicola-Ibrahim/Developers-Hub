"""Current-state operation progress adapter for HTTP consumers."""

from uuid import UUID

from devops_platform.application.interfaces.module import DeveloperPlatformModule as PlatformModule
from devops_platform.application.interfaces.operation_progress import OperationProgressReader
from devops_platform.application.resource_management.get_operation.query import ReadOperation
from devops_platform.application.resource_management.read_models import OperationDetails
from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.result import Result


class CurrentOperationProgressReader(OperationProgressReader):
    """Read progress through the platform's authorized query and transaction boundary."""

    def __init__(self, module: PlatformModule) -> None:
        self._module = module

    async def read(
        self,
        access: AccessContext | BrowserTargetAccess,
        operation_id: UUID,
    ) -> Result[OperationDetails]:
        return await self._module.query(ReadOperation(access=access, operation_id=operation_id))
