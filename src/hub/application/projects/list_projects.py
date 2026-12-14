from abc import ABC, abstractmethod
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ProjectEnvironment(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    name: str
    lifetime: str = "ephemeral"
    maximum_lifetime_seconds: int | None
    customer_server_id: UUID | None = None
    domain: str | None = None


class ProjectSummary(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    organization_id: UUID
    name: str
    environments: tuple[ProjectEnvironment, ...]


class ListProjectsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[ProjectSummary, ...]


class ListProjectsReader(ABC):
    @abstractmethod
    async def list_projects(self, user_id: UUID) -> ListProjectsResult: ...


class ListProjectsQuery(BaseModel, Query[ListProjectsResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.list", resource="project"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


@query_handler(ListProjectsQuery)
class ListProjectsHandler:
    def __init__(self, repository: ListProjectsReader, principal: AuthenticatedPrincipal) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListProjectsQuery) -> ListProjectsResult:
        return await self.repository.list_projects(self.principal.user_id)
