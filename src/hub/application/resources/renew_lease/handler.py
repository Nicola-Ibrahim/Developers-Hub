from hub.application.interfaces.resources import (
    ResourceRepository,
)
from hub.application.resources.read_models import ResourceDetails
from hub.application.resources.renew_lease.command import (
    RenewDatabaseLeaseCommand,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.resources.resource import ResourceRevision, ResourceRevisionConflict
from shared.mediator import command_handler


@command_handler(RenewDatabaseLeaseCommand)
class RenewDatabaseLeaseHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: RenewDatabaseLeaseCommand) -> ResourceDetails:
        resource = await self.repository.get_for_update(resource_id=command.resource_id)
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
