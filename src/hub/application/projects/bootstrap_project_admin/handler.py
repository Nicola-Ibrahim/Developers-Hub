from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.bootstrap_project_admin.command import (
    BootstrapProjectAdmin,
)
from shared.application.interfaces.unit_of_work import UnitOfWork
from shared.mediator import CommandHandler


class BootstrapProjectAdminHandler(CommandHandler[BootstrapProjectAdmin]):
    def __init__(self, repository: ProjectMembershipRepository, unit: UnitOfWork) -> None:
        self.repository, self.unit = repository, unit

    async def execute(self, command: BootstrapProjectAdmin) -> None:
        await self.unit.run(
            lambda: self.repository.bootstrap_project_admin(
                user_id=command.user_id, project_id=command.project_id, now=command.now
            ),
            lambda result: result,
        )
