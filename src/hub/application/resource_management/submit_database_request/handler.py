"""Accept an idempotent temporary database request."""

from uuid import UUID, uuid4

from hub.application.interfaces.resources import RequestFingerprint, ResourceRepository
from hub.application.resource_management.catalog.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resource_management.submit_database_request.command import (  # noqa: E501
    RequestTemporaryDatabase,
)
from hub.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.resource_management.idempotency_key import IdempotencyKey
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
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
        assert message.project_id is not None
        assert message.actor_id is not None
        command = message.request
        idempotency_key = IdempotencyKey(message.idempotency_key)
        request_hash = self.fingerprint.for_value(command)
        replay = await self.repository.replay_request(
            project_id=message.project_id,
            actor_id=message.actor_id,
            key=idempotency_key,
            request_hash=request_hash,
        )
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
            owner_id=message.actor_id,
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
            project_id=message.project_id,
            actor_id=message.actor_id,
            lifecycle=lifecycle,
            key=idempotency_key,
            request_hash=request_hash,
        )
        return AcceptedDatabaseRequest(accepted.resource_id, accepted.operation_id, accepted.status)
