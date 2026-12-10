from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.manage_project_membership.command import (
    ManageProjectMembershipCommand,
)
from hub.application.projects.manage_project_membership.result import ProjectMembershipChanged
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.projects.membership_policy import ProjectMembershipPolicy
from hub.domain.projects.project_membership import ProjectMembership
from hub.domain.projects.project_role import ProjectRole
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import command_handler


@command_handler(ManageProjectMembershipCommand)
class ManageProjectMembershipHandler:
    def __init__(
        self, repository: ProjectMembershipRepository, principal: AuthenticatedPrincipal
    ) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, command: ManageProjectMembershipCommand) -> ProjectMembershipChanged:
        assert command.project_id is not None
        role = ProjectRole(command.role) if command.role is not None else None
        active, current_role, admin_count = await self.repository.membership_state(
            user_id=command.user_id,
            project_id=command.project_id,
        )
        if not active:
            raise PlatformRequestError(
                "membership_target_not_found", "Active user and project are required", 404
            )
        try:
            ProjectMembershipPolicy(admin_count).require_membership_change(
                actor_id=self.principal.user_id,
                member_id=command.user_id,
                current_role=current_role,
                role=role,
            )
            membership = None
            if role is not None:
                membership = (
                    ProjectMembership(
                        command.user_id, command.project_id, current_role
                    ).change_role(role)
                    if current_role is not None
                    else ProjectMembership(command.user_id, command.project_id, role)
                )
        except DomainError as error:
            raise PlatformRequestError("membership_change_rejected", error.message, 409) from error
        await self.repository.save_membership(
            membership=membership,
            user_id=command.user_id,
            project_id=command.project_id,
        )
        return ProjectMembershipChanged(command.project_id, command.user_id, role)
