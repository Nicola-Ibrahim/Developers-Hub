from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import OperationProjection, ResourceRepository
from hub.application.shared.errors import resource_not_found
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetOperationResult(OperationProjection):
    pass


class GetOperationQuery(BaseModel, Query[GetOperationResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.operations.get", resource="resource"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    operation_id: UUID


@query_handler(GetOperationQuery)
class ReadOperationHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetOperationQuery) -> GetOperationResult:
        operation = await self.repository.find_operation(query.operation_id)
        if operation is None:
            raise resource_not_found()
        return GetOperationResult.model_validate(operation.model_dump())
