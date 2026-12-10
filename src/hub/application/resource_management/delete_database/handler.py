from uuid import uuid4

from hub.application.interfaces.resources import ResourceRepository
from hub.application.resource_management.delete_database.command import (
    DeleteDatabaseCommand,
)
from hub.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from shared.mediator import command_handler


@command_handler(DeleteDatabaseCommand)
class DeleteDatabaseHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: DeleteDatabaseCommand) -> AcceptedDatabaseRequest:
        assert command.project_id is not None
        resource = await self.repository.get_for_update(
            project_id=command.project_id, resource_id=command.resource_id
        )
        now = await self.repository.current_time()
        existing = await self.repository.load_deletion_operation(
            resource_id=resource.id,
            resource_generation=resource.deletion_generation,
        )
        try:
            deleting, operation, enqueue = resource.request_deletion_operation(
                existing,
                operation_id=uuid4(),
                now=now,
            )
        except DomainError as error:
            raise PlatformRequestError("invalid_resource_transition", error.message, 409) from error
        if not enqueue:
            return AcceptedDatabaseRequest(deleting.id, operation.id, operation.status)
        accepted = await self.repository.save_deletion(deleting, operation, reason="requested")
        return AcceptedDatabaseRequest(accepted.resource_id, accepted.operation_id, accepted.status)
