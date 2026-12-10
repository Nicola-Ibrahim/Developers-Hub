from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository, RepositoryMember
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListRepositoryMembersQuery(BaseModel, Query[tuple[RepositoryMember, ...]]):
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

    async def execute(self, query: ListRepositoryMembersQuery) -> tuple[RepositoryMember, ...]:
        return await self.repository.list_repository_members(
            project_id=query.project_id, repository_id=query.repository_id
        )
