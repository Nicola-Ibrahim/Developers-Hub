"""Read recent builds for one connected repository."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.delivery.builds.get_build import BuildResult
from hub.application.interfaces.delivery import BuildRepository
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListBuildsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[BuildResult, ...]


class ListBuildsQuery(BaseModel, Query[ListBuildsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.builds.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID
    limit: int = Field(default=50, ge=1, le=100)


@query_handler(ListBuildsQuery)
class ListBuildsHandler:
    def __init__(self, repository: BuildRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListBuildsQuery) -> ListBuildsResult:
        builds = await self._repository.list(
            project_id=query.project_id,
            repository_id=query.repository_id,
            limit=query.limit,
        )
        return ListBuildsResult(items=tuple(BuildResult.from_build(build) for build in builds))
