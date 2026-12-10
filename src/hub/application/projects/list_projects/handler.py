from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.list_projects.query import ListProjectsQuery
from hub.application.projects.result import ProjectDetails
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import query_handler


@query_handler(ListProjectsQuery)
class ReadProjectsHandler:
    def __init__(self, repository: ProjectRepository, principal: AuthenticatedPrincipal) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListProjectsQuery) -> tuple[ProjectDetails, ...]:
        return await self.repository.list_projects(self.principal.user_id)
