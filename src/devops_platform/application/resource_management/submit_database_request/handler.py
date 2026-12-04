"""Accept an idempotent temporary database request."""

from uuid import UUID, uuid4

from devops_platform.application.interfaces.resources import ResourceRepository
from devops_platform.application.interfaces.software_delivery import RequestFingerprint
from devops_platform.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from devops_platform.application.resource_management.submit_database_request.command import (
    RequestTemporaryDatabase,
)
from devops_platform.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.domain.aggregates.resource_lifecycle import ResourceLifecycle
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.resource_name import ResourceName
from devops_platform.domain.value_objects.resource_spec import ResourceSpec
from shared.mediator import CommandHandler


class RequestTemporaryDatabaseHandler(CommandHandler[RequestTemporaryDatabase]):
    def __init__(
        self,
        repository: ResourceRepository,
        catalog: ApprovedPostgresCatalog,
        fingerprint: RequestFingerprint,
        installation_id: UUID | None,
    ) -> None:
        self.repository = repository
        self.catalog = catalog
        self.fingerprint = fingerprint
        self.installation_id = installation_id

    async def execute(self, message: RequestTemporaryDatabase) -> AcceptedDatabaseRequest:
        access, command = message.access, message.request
        idempotency_key = IdempotencyKey(message.idempotency_key)
        request_hash = self.fingerprint.for_value(command)
        replay = await self.repository.replay_request(access, idempotency_key, request_hash)
        if replay is not None:
            return AcceptedDatabaseRequest(replay.resource_id, replay.operation_id, replay.status)
        option = self.catalog.require_option(command)
        if self.installation_id is None:
            raise PlatformRequestError(
                "installation_not_configured", "Platform installation is not configured", 503
            )
        lifecycle = ResourceLifecycle.request(
            resource_id=uuid4(),
            project_id=command.project_id,
            environment_id=command.environment_id,
            owner_id=access.user_id,
            installation_id=self.installation_id,
            name=ResourceName(command.display_name),
            specification=ResourceSpec(
                command.template_id,
                command.version,
                command.target_id,
                command.size_id,
                option.size.cpu_millis,
                option.size.memory_bytes,
                option.size.storage_bytes,
                option.max_lifetime_seconds,
                option.size.storage_enforcement,
            ),
            now=message.now,
            ttl_seconds=command.ttl_seconds,
            max_lifetime_seconds=option.max_lifetime_seconds,
        )
        accepted = await self.repository.accept_database_request(
            access,
            lifecycle,
            idempotency_key,
            request_hash,
        )
        return AcceptedDatabaseRequest(accepted.resource_id, accepted.operation_id, accepted.status)
