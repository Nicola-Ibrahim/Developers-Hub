"""Accept a build only for an immutable commit and a configured image-build target."""

from typing import ClassVar, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from hub.application.integrations.repository_provider_access import get_repository_provider_access
from hub.application.interfaces.delivery import BuildRepository, BuildTaskScheduler
from hub.application.interfaces.integrations import IntegrationRepository
from hub.application.resources.catalog import ApprovedResourceCatalog
from hub.domain.delivery.build import Build, BuildStatus
from hub.domain.delivery.source_revision import SourceRevision
from hub.domain.resources.target import TargetCapability
from shared.mediator import AuthorizationMetadata, Command, command_handler


class AcceptedBuild(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    build_id: UUID
    project_id: UUID
    repository_id: UUID
    source_commit_sha: str
    status: BuildStatus
    generation: int


class RequestBuildCommand(BaseModel, Command[AcceptedBuild]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.builds.request", resource="repository"
    )

    project_id: UUID
    repository_id: UUID
    source_commit_sha: str = Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
    dockerfile_path: str = Field(default="Dockerfile", min_length=1, max_length=255)
    build_context: str = Field(default=".", min_length=1, max_length=255)
    architecture: Literal["linux_amd64", "linux_arm64"] = "linux_amd64"


@command_handler(RequestBuildCommand)
class RequestBuildHandler:
    def __init__(
        self,
        repository: BuildRepository,
        integrations: IntegrationRepository,
        scheduler: BuildTaskScheduler,
        catalog: ApprovedResourceCatalog,
        build_target_id: str,
    ) -> None:
        self.repository = repository
        self.integrations = integrations
        self.scheduler = scheduler
        self.catalog = catalog
        self.build_target_id = build_target_id

    async def execute(self, command: RequestBuildCommand) -> AcceptedBuild:
        target = self.catalog.require_target(self.build_target_id)
        target.require(TargetCapability.IMAGE_BUILD)
        await get_repository_provider_access(
            self.integrations,
            project_id=command.project_id,
            repository_id=command.repository_id,
        )
        capacity = await self.repository.lock_build_capacity(
            target_id=target.id,
            capacity=target.capacity,
        )
        capacity.require_available()
        now = await self.repository.current_time()
        build = Build.accept(
            build_id=uuid4(),
            project_id=command.project_id,
            repository_id=command.repository_id,
            target=target,
            source_revision=SourceRevision(command.source_commit_sha),
            architecture=command.architecture,
            dockerfile_path=command.dockerfile_path,
            build_context=command.build_context,
            now=now,
        )
        await self.repository.add(build)
        await self.scheduler.schedule(build.id, build.generation, available_at=now)
        return AcceptedBuild(
            build_id=build.id,
            project_id=build.project_id,
            repository_id=build.repository_id,
            source_commit_sha=build.source_revision.commit_sha,
            status=build.status,
            generation=build.generation,
        )
