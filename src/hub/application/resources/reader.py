"""Resource read contracts and committed operation progress subscription."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING
from uuid import UUID

from hub.domain.resources.resource import ResourceStatus

if TYPE_CHECKING:
    from hub.application.resources.get_operation import GetOperationResult
    from hub.application.resources.get_resource import GetResourceResult
    from hub.application.resources.list_resources import ListResourcesResult


class ResourceReader(ABC):
    @abstractmethod
    async def list_resources(
        self,
        project_id: UUID,
        after: UUID | None,
        limit: int,
        *,
        status: ResourceStatus | None = None,
    ) -> ListResourcesResult: ...

    @abstractmethod
    async def find_resource(self, resource_id: UUID) -> GetResourceResult | None: ...

    @abstractmethod
    async def find_operation(self, operation_id: UUID) -> GetOperationResult | None: ...
