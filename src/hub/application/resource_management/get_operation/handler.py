from hub.application.interfaces.resources import ResourceRepository
from hub.application.resource_management.get_operation.query import (
    ReadOperation,
)
from hub.application.resource_management.read_models import OperationDetails
from hub.application.shared.dto import require_resolved_access
from hub.application.shared.errors import resource_not_found
from shared.mediator import QueryHandler


class ReadOperationHandler(QueryHandler[ReadOperation]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: ReadOperation) -> OperationDetails:
        operation = await self.repository.find_operation(
            require_resolved_access(query.access).project_id, query.operation_id
        )
        if operation is None:
            raise resource_not_found()
        return operation
