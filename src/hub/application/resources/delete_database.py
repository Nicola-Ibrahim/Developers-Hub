from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import ResourceRepository
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import TransitionViolation
from hub.domain.resources.operation import OperationStatus
from shared.mediator import AuthorizationMetadata, Command, command_handler


class DatabaseDeletionRequested(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID
    operation_id: UUID
    status: OperationStatus


class DeleteDatabaseCommand(BaseModel, Command[DatabaseDeletionRequested]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.database.delete", resource="resource"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID


@command_handler(DeleteDatabaseCommand)
class DeleteDatabaseHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: DeleteDatabaseCommand) -> DatabaseDeletionRequested:
        resource = await self.repository.get_for_update(resource_id=command.resource_id)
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
        except TransitionViolation as error:
            raise HubApplicationError(
                "invalid_resource_transition", error.message, kind="conflict"
            ) from error
        if not enqueue:
            return DatabaseDeletionRequested(
                resource_id=deleting.id, operation_id=operation.id, status=operation.status
            )
        accepted = await self.repository.save_deletion(deleting, operation, reason="requested")
        return DatabaseDeletionRequested(
            resource_id=accepted.resource_id,
            operation_id=accepted.id,
            status=accepted.status,
        )
