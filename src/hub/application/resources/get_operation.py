from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import ResourceRepository
from hub.application.resources.read_models import OperationDetails
from hub.application.shared.errors import resource_not_found
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetOperationQuery(BaseModel, Query[OperationDetails]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.operations.get", resource="resource"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    operation_id: UUID


@query_handler(GetOperationQuery)
class ReadOperationHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetOperationQuery) -> OperationDetails:
        operation = await self.repository.find_operation(query.operation_id)
        if operation is None:
            raise resource_not_found()
        return operation
