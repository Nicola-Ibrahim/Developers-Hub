from hub.application.interfaces.project_access import ProjectAccessRepository
from hub.application.project_access.manage_project_membership.command import (
    ManageProjectMembership,
)
from hub.domain.projects.project_role import ProjectRole
from shared.mediator import CommandHandler


class ManageProjectMembershipHandler(CommandHandler[ManageProjectMembership]):
    def __init__(self, repository: ProjectAccessRepository) -> None:
        self.repository = repository

    async def execute(self, command: ManageProjectMembership) -> None:
        role = ProjectRole(command.role) if command.role is not None else None
        await self.repository.set_membership(
            actor_id=command.access.user_id,
            user_id=command.user_id,
            project_id=command.project_id,
            role=role,
            now=command.now,
        )
