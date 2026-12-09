from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.bootstrap_project_admin.command import (
    BootstrapProjectAdminCommand,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.projects.membership_policy import ProjectMembershipPolicy
from hub.domain.projects.project_membership import ProjectMembership
from hub.domain.projects.project_role import ProjectRole
from shared.mediator import command_handler


@command_handler(BootstrapProjectAdminCommand)
class BootstrapProjectAdminHandler:
    def __init__(self, repository: ProjectMembershipRepository) -> None:
        self.repository = repository

    async def execute(self, command: BootstrapProjectAdminCommand) -> ProjectMembership:
        assert command.project_id is not None
        active, _current_role, admin_count = await self.repository.membership_state(
            user_id=command.user_id, project_id=command.project_id
        )
        try:
            ProjectMembershipPolicy(admin_count).require_first_admin(active_user=active)
        except DomainError as error:
            raise PlatformRequestError(
                "project_admin_bootstrap_rejected", error.message, 409
            ) from error
        membership = ProjectMembership(command.user_id, command.project_id, ProjectRole("admin"))
        await self.repository.save_membership(
            actor_id=None,
            membership=membership,
            user_id=command.user_id,
            project_id=command.project_id,
            now=command.now,
            activity_action="first_project_admin_bootstrapped",
        )
        return membership
