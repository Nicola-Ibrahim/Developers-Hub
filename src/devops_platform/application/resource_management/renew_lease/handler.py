from devops_platform.application.interfaces.resources import (
    ResourceRepository,
    ResourceSnapshot,
)
from devops_platform.application.resource_management.renew_lease.command import (
    RenewDatabase,
)
from devops_platform.application.shared.dto import require_resolved_access
from shared.mediator import CommandHandler


class RenewDatabaseLeaseHandler(CommandHandler[RenewDatabase]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: RenewDatabase) -> ResourceSnapshot:
        access = require_resolved_access(command.access)
        return await self.repository.renew(
            access=access,
            resource_id=command.resource_id,
            revision=command.expected_revision,
            expiry=command.expires_at,
        )
