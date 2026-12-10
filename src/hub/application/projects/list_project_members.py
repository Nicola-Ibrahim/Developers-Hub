from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.projects import ProjectMembershipRepository
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ProjectMemberDetails(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    user_id: UUID
    username: str
    role: str
    is_active: bool


class ListProjectMembersResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[ProjectMemberDetails, ...]


class ListProjectMembersQuery(BaseModel, Query[ListProjectMembersResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.members.list", resource="project"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID


@query_handler(ListProjectMembersQuery)
class ListProjectMembersHandler:
    def __init__(self, repository: ProjectMembershipRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProjectMembersQuery) -> ListProjectMembersResult:
        rows = await self.repository.list_project_members(project_id=query.project_id)
        return ListProjectMembersResult(
            items=tuple(
                ProjectMemberDetails(
                    user_id=user_id,
                    username=username,
                    role=role,
                    is_active=is_active,
                )
                for user_id, username, role, is_active in rows
            )
        )
