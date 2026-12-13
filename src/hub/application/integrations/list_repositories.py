from abc import ABC, abstractmethod
from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Query, query_handler


class RepositoryDetails(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    connected: bool


class ListRepositoriesResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[RepositoryDetails, ...]


class ListRepositoriesReader(ABC):
    @abstractmethod
    async def list_repositories(
        self,
        *,
        project_id: UUID,
        user_id: UUID,
        visibility: Literal["all", "assigned"],
    ) -> ListRepositoriesResult: ...


class ListRepositoriesQuery(BaseModel, Query[ListRepositoriesResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repositories.list", resource="repository"
    )

    project_id: UUID
    visibility: Literal["all", "assigned"] = "assigned"


@query_handler(ListRepositoriesQuery)
class ListRepositoriesHandler:
    def __init__(
        self, repository: ListRepositoriesReader, principal: AuthenticatedPrincipal
    ) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListRepositoriesQuery) -> ListRepositoriesResult:
        return await self.repository.list_repositories(
            project_id=query.project_id,
            user_id=self.principal.user_id,
            visibility=query.visibility,
        )
