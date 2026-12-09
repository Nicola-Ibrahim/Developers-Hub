from hub.application.interfaces.resources import ResourceRepository
from hub.application.resource_management.list_resources.query import (
    ListResourcesQuery,
)
from hub.application.resource_management.read_models import ResourceDetails
from hub.application.shared.errors import PlatformRequestError
from hub.domain.resource_management.statuses import ResourceStatus
from shared.mediator import query_handler


@query_handler(ListResourcesQuery)
class ReadResourcesHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListResourcesQuery) -> tuple[ResourceDetails, ...]:
        assert query.project_id is not None
        try:
            status = ResourceStatus(query.status) if query.status is not None else None
        except ValueError as error:
            raise PlatformRequestError(
                "invalid_resource_status", "Resource status is invalid", 422
            ) from error
        return await self.repository.list_resources(
            query.project_id, query.after, query.limit + 1, status=status
        )
