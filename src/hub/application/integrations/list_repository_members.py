from abc import ABC, abstractmethod
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.shared.errors import HubApplicationError
from shared.mediator import AuthorizationMetadata, Query, query_handler


class RepositoryMemberResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    user_id: UUID
    role: str


class ListRepositoryMembersResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[RepositoryMemberResult, ...]


class ListRepositoryMembersReader(ABC):
    @abstractmethod
    async def list_repository_members(
        self, *, project_id: UUID, repository_id: UUID
    ) -> ListRepositoryMembersResult | None: ...


class ListRepositoryMembersQuery(BaseModel, Query[ListRepositoryMembersResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repository_access.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@query_handler(ListRepositoryMembersQuery)
class ListRepositoryMembersHandler:
    def __init__(self, repository: ListRepositoryMembersReader) -> None:
        self.repository = repository

    async def execute(self, query: ListRepositoryMembersQuery) -> ListRepositoryMembersResult:
        result = await self.repository.list_repository_members(
            project_id=query.project_id, repository_id=query.repository_id
        )
        if result is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        return result
