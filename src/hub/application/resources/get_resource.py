from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import ResourceProjection, ResourceRepository
from hub.application.shared.errors import resource_not_found
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetResourceResult(ResourceProjection):
    pass


class GetResourceQuery(BaseModel, Query[GetResourceResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.get", resource="resource"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID


@query_handler(GetResourceQuery)
class ReadResourceHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetResourceQuery) -> GetResourceResult:
        resource = await self.repository.find_resource(query.resource_id)
        if resource is None:
            raise resource_not_found()
        return GetResourceResult.model_validate(resource.model_dump())
