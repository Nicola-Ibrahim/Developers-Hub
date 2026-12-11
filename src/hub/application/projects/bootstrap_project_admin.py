from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import MembershipPolicyViolation
from hub.domain.projects.membership import ProjectMembership, ProjectMembershipPolicy, ProjectRole
from shared.mediator import AuthorizationMetadata, Command, command_handler


class ProjectAdminBootstrapped(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    user_id: UUID
    role: str


class BootstrapProjectAdminCommand(BaseModel, Command[ProjectAdminBootstrapped]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="projects.admin.bootstrap", resource="project", mode="internal"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    user_id: UUID
    project_id: UUID
    now: datetime


@command_handler(BootstrapProjectAdminCommand)
class BootstrapProjectAdminHandler:
    def __init__(self, repository: ProjectMembershipRepository) -> None:
        self.repository = repository

    async def execute(self, command: BootstrapProjectAdminCommand) -> ProjectAdminBootstrapped:
        active, _current_role, admin_count = await self.repository.membership_state(
            user_id=command.user_id, project_id=command.project_id
        )
        try:
            ProjectMembershipPolicy(admin_count).require_first_admin(active_user=active)
        except MembershipPolicyViolation as error:
            raise HubApplicationError(
                "project_admin_bootstrap_rejected", error.message, kind="conflict"
            ) from error
        membership = ProjectMembership(command.user_id, command.project_id, ProjectRole("admin"))
        await self.repository.save_membership(
            membership=membership,
            user_id=command.user_id,
            project_id=command.project_id,
        )
        return ProjectAdminBootstrapped(
            project_id=membership.project_id,
            user_id=membership.user_id,
            role=membership.role.value,
        )
