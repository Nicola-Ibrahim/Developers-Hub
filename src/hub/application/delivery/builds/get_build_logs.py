"""Read the bounded output from the current immutable build generation."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.delivery import BuildLogReader, BuildRepository
from hub.application.shared.errors import HubApplicationError
from shared.mediator import AuthorizationMetadata, Query, query_handler


class BuildLogsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    build_id: UUID
    generation: int
    content: str = Field(repr=False)


class GetBuildLogsQuery(BaseModel, Query[BuildLogsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.builds.get", resource="repository"
    )

    project_id: UUID
    repository_id: UUID
    build_id: UUID


@query_handler(GetBuildLogsQuery)
class GetBuildLogsHandler:
    def __init__(self, builds: BuildRepository, logs: BuildLogReader) -> None:
        self._builds = builds
        self._logs = logs

    async def execute(self, query: GetBuildLogsQuery) -> BuildLogsResult:
        build = await self._builds.get(
            project_id=query.project_id,
            repository_id=query.repository_id,
            build_id=query.build_id,
        )
        if build is None:
            raise HubApplicationError("build_not_found", "Build was not found", kind="not_found")
        content = await self._logs.get_logs(
            project_id=query.project_id,
            repository_id=query.repository_id,
            build_id=query.build_id,
        )
        return BuildLogsResult(
            build_id=build.id,
            generation=build.generation,
            content=content or "",
        )
