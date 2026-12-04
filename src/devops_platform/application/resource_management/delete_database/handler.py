from devops_platform.application.interfaces.resources import ResourceRepository
from devops_platform.application.resource_management.delete_database.command import (
    DeleteDatabase,
)
from devops_platform.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from devops_platform.application.shared.dto import require_resolved_access
from shared.mediator import CommandHandler


class DeleteTemporaryDatabaseHandler(CommandHandler[DeleteDatabase]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: DeleteDatabase) -> AcceptedDatabaseRequest:
        access = require_resolved_access(command.access)
        accepted = await self.repository.delete(access=access, resource_id=command.resource_id)
        return AcceptedDatabaseRequest(accepted.resource_id, accepted.operation_id, accepted.status)
