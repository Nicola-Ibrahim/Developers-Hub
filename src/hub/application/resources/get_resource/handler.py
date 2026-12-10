from hub.application.interfaces.resources import ResourceRepository
from hub.application.resources.get_resource.query import GetResourceQuery
from hub.application.resources.read_models import ResourceDetails
from hub.application.shared.errors import resource_not_found
from shared.mediator import query_handler


@query_handler(GetResourceQuery)
class ReadResourceHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetResourceQuery) -> ResourceDetails:
        resource = await self.repository.find_resource(query.resource_id)
        if resource is None:
            raise resource_not_found()
        return resource
