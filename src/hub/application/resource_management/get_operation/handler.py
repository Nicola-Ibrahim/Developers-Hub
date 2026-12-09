from hub.application.interfaces.resources import ResourceRepository
from hub.application.resource_management.get_operation.query import (
    GetOperationQuery,
)
from hub.application.resource_management.read_models import OperationDetails
from hub.application.shared.errors import resource_not_found
from shared.mediator import query_handler


@query_handler(GetOperationQuery)
class ReadOperationHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetOperationQuery) -> OperationDetails:
        assert query.project_id is not None
        operation = await self.repository.find_operation(query.project_id, query.operation_id)
        if operation is None:
            raise resource_not_found()
        return operation
