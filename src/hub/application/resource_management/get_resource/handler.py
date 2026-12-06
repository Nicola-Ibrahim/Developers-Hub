from hub.application.interfaces.resources import ResourceRepository
from hub.application.resource_management.get_resource.query import ReadResource
from hub.application.resource_management.read_models import ResourceDetails
from hub.application.shared.dto import require_resolved_access
from hub.application.shared.errors import resource_not_found
from shared.mediator import QueryHandler


class ReadResourceHandler(QueryHandler[ReadResource]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: ReadResource) -> ResourceDetails:
        resource = await self.repository.find_resource(
            require_resolved_access(query.access).project_id, query.resource_id
        )
        if resource is None:
            raise resource_not_found()
        return resource
