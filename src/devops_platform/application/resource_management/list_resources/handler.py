from devops_platform.application.interfaces.resources import ResourceRepository
from devops_platform.application.resource_management.list_resources.query import ReadResources
from devops_platform.application.resource_management.read_models import ResourceDetails
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.domain.value_objects.statuses import ResourceStatus
from shared.mediator import QueryHandler


class ReadResourcesHandler(QueryHandler[ReadResources]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: ReadResources) -> tuple[ResourceDetails, ...]:
        try:
            status = ResourceStatus(query.status) if query.status is not None else None
        except ValueError as error:
            raise PlatformRequestError(
                "invalid_resource_status", "Resource status is invalid", 422
            ) from error
        return await self.repository.list_resources(
            query.project_id, query.after, query.limit + 1, status=status
        )
