from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.projects import ProjectProjection, ProjectRepository
from hub.application.shared.errors import resource_not_found
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetProjectResult(ProjectProjection):
    pass


class GetProjectQuery(BaseModel, Query[GetProjectResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.get", resource="project"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID


@query_handler(GetProjectQuery)
class ReadProjectHandler:
    def __init__(self, repository: ProjectRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetProjectQuery) -> GetProjectResult:
        project = await self.repository.get_project(query.project_id)
        if project is None:
            raise resource_not_found()
        return GetProjectResult.model_validate(project.model_dump())
