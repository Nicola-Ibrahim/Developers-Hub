from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import (
    ResourceProjection,
    ResourceRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError
from hub.domain.resources.resource import ResourceRevision, ResourceRevisionConflict
from shared.mediator import AuthorizationMetadata, Command, command_handler


class RenewDatabaseLeaseResult(ResourceProjection):
    pass


class RenewDatabaseLeaseCommand(BaseModel, Command[RenewDatabaseLeaseResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.lease.renew", resource="resource"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID
    expected_revision: int
    expires_at: datetime


@command_handler(RenewDatabaseLeaseCommand)
class RenewDatabaseLeaseHandler:
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, command: RenewDatabaseLeaseCommand) -> RenewDatabaseLeaseResult:
        resource = await self.repository.get_for_update(resource_id=command.resource_id)
        now = await self.repository.current_time()
        try:
            renewed = resource.renew(
                expected_revision=ResourceRevision(command.expected_revision),
                requested_expiry=command.expires_at,
                now=now,
            )
        except ResourceRevisionConflict as error:
            raise HubApplicationError(
                "revision_conflict", "Resource changed; refresh before retrying", kind="conflict"
            ) from error
        except DomainError as error:
            raise HubApplicationError("invalid_lease", error.message, kind="conflict") from error
        result = await self.repository.save_renewal(renewed)
        return RenewDatabaseLeaseResult.model_validate(result.model_dump())
