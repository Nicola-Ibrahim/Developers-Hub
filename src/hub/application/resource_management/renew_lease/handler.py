from hub.application.interfaces.resources import (
    ResourceRepository,
    ResourceSnapshot,
)
from hub.application.resource_management.renew_lease.command import (
    RenewDatabaseCommand,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.resource_management.resource import ResourceRevisionConflict
from hub.domain.resource_management.revision import ResourceRevision
from shared.mediator import command_handler


@command_handler(RenewDatabaseCommand)
class RenewDatabaseLeaseHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: RenewDatabaseCommand) -> ResourceSnapshot:
        assert command.project_id is not None
        resource = await self.repository.get_for_update(
            project_id=command.project_id, resource_id=command.resource_id
        )
        now = await self.repository.current_time()
        try:
            renewed = resource.renew(
                expected_revision=ResourceRevision(command.expected_revision),
                requested_expiry=command.expires_at,
                now=now,
            )
        except ResourceRevisionConflict as error:
            raise PlatformRequestError(
                "revision_conflict", "Resource changed; refresh before retrying", 409
            ) from error
        except DomainError as error:
            raise PlatformRequestError("invalid_lease", error.message, 409) from error
        return await self.repository.save_renewal(renewed)
