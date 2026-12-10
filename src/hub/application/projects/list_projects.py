from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.result import ProjectDetails
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListProjectsQuery(BaseModel, Query[tuple[ProjectDetails, ...]]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.list", resource="project"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


@query_handler(ListProjectsQuery)
class ReadProjectsHandler:
    def __init__(self, repository: ProjectRepository, principal: AuthenticatedPrincipal) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListProjectsQuery) -> tuple[ProjectDetails, ...]:
        return await self.repository.list_projects(self.principal.user_id)
