from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository
from hub.application.shared.errors import HubApplicationError
from hub.domain.integrations.access import RepositoryAccess, RepositoryRole
from shared.mediator import AuthorizationMetadata, Command, command_handler


class GrantRepositoryAccessResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    repository_id: UUID
    user_id: UUID
    role: str


class GrantRepositoryAccessCommand(BaseModel, Command[GrantRepositoryAccessResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repository_access.grant", resource="repository"
    )

    project_id: UUID
    repository_id: UUID
    user_id: UUID
    role: str


@command_handler(GrantRepositoryAccessCommand)
class GrantRepositoryAccessHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, command: GrantRepositoryAccessCommand) -> GrantRepositoryAccessResult:
        role = RepositoryRole.parse(command.role)
        access = RepositoryAccess(command.repository_id, command.user_id, role)
        if not await self.repository.project_member_exists(
            project_id=command.project_id,
            user_id=command.user_id,
        ):
            raise HubApplicationError(
                "project_member_required",
                "Repository access can only be granted to a project member",
                kind="conflict",
            )
        await self.repository.grant_repository_access(
            project_id=command.project_id,
            access=access,
        )
        return GrantRepositoryAccessResult(
            repository_id=access.repository_id,
            user_id=access.user_id,
            role=access.role.value,
        )
