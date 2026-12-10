from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.shared.dto import ProjectMemberDetails
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListProjectMembersQuery(BaseModel, Query[tuple[ProjectMemberDetails, ...]]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.members.list", resource="project"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID


@query_handler(ListProjectMembersQuery)
class ListProjectMembersHandler:
    def __init__(self, repository: ProjectMembershipRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProjectMembersQuery) -> tuple[ProjectMemberDetails, ...]:
        return await self.repository.list_project_members(project_id=query.project_id)
