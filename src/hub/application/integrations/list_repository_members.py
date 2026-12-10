from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    IntegrationRepository,
    RepositoryMemberProjection,
)
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListRepositoryMembersResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[RepositoryMemberProjection, ...]


class ListRepositoryMembersQuery(BaseModel, Query[ListRepositoryMembersResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repository_access.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@query_handler(ListRepositoryMembersQuery)
class ListRepositoryMembersHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListRepositoryMembersQuery) -> ListRepositoryMembersResult:
        return ListRepositoryMembersResult(
            items=await self.repository.list_repository_members(
                project_id=query.project_id, repository_id=query.repository_id
            )
        )
