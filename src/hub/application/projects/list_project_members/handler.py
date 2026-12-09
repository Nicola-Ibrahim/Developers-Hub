from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.list_project_members.query import (
    ListProjectMembersQuery,
    ProjectMemberDetails,
)
from shared.mediator import query_handler


@query_handler(ListProjectMembersQuery)
class ListProjectMembersHandler:
    def __init__(self, repository: ProjectMembershipRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProjectMembersQuery) -> tuple[ProjectMemberDetails, ...]:
        assert query.project_id is not None
        return await self.repository.list_project_members(project_id=query.project_id)
