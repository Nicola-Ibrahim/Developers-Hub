"""Accept an idempotent temporary database request."""

from uuid import UUID, uuid4

from hub.application.interfaces.resources import RequestFingerprint, ResourceRepository
from hub.application.resource_management.catalog.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resource_management.submit_database_request.command import (  # noqa: E501
    RequestTemporaryDatabaseCommand,
)
from hub.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.resource_management.admission import ResourceAdmission
from hub.domain.resource_management.capacity import Capacity
from hub.domain.resource_management.idempotency_key import IdempotencyKey
from hub.domain.resource_management.operation import ResourceOperation
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import command_handler


@command_handler(RequestTemporaryDatabaseCommand)
class RequestTemporaryDatabaseHandler:
    def __init__(
        self,
        repository: ResourceRepository,
        catalog: ApprovedPostgresCatalog,
        fingerprint: RequestFingerprint,
        installation_id: UUID | None,
        principal: AuthenticatedPrincipal,
    ) -> None:
        self.repository = repository
        self.catalog = catalog
        self.fingerprint = fingerprint
        self.installation_id = installation_id
        self.principal = principal

    async def execute(self, command: RequestTemporaryDatabaseCommand) -> AcceptedDatabaseRequest:
        assert command.project_id is not None
        actor_id = self.principal.user_id
        idempotency_key = IdempotencyKey(command.idempotency_key)
        request = command.request
        request_hash = self.fingerprint.for_value(request)
        replay = await self.repository.replay_request(
            project_id=command.project_id,
            actor_id=actor_id,
            key=idempotency_key,
            request_hash=request_hash,
        )
        if replay is not None:
            return AcceptedDatabaseRequest(replay.resource_id, replay.operation_id, replay.status)
        option = self.catalog.require_option(request)
        if self.installation_id is None:
            raise PlatformRequestError(
                "installation_not_configured", "Platform installation is not configured", 503
            )
        lifecycle = ResourceLifecycle.request(
            resource_id=uuid4(),
            project_id=command.project_id,
            environment_id=request.environment_id,
            owner_id=actor_id,
            installation_id=self.installation_id,
            name=ResourceName(request.display_name),
            specification=ResourceSpec(
                request.template_id,
                request.version,
                request.target_id,
                request.size_id,
                option.size.cpu_millis,
                option.size.memory_bytes,
                option.size.storage_bytes,
                option.max_lifetime_seconds,
                option.size.storage_enforcement,
            ),
            now=command.now,
            ttl_seconds=request.ttl_seconds,
            max_lifetime_seconds=option.max_lifetime_seconds,
        )
        admission = await self.repository.lock_admission(
            project_id=command.project_id,
            actor_id=actor_id,
            lifecycle=lifecycle,
            key=idempotency_key,
            request_hash=request_hash,
        )
        if not isinstance(admission, ResourceAdmission):
            return AcceptedDatabaseRequest(
                admission.resource_id, admission.operation_id, admission.status
            )
        try:
            admission.require_matches(lifecycle)
        except DomainError as error:
            raise PlatformRequestError(
                "resource_scope_invalid", "Resource request is outside the project scope", 404
            ) from error
        try:
            admission.require_available(
                Capacity(
                    1,
                    lifecycle.resource.specification.cpu_millis,
                    lifecycle.resource.specification.memory_bytes,
                    lifecycle.resource.specification.storage_bytes,
                )
            )
        except DomainError as error:
            raise PlatformRequestError(
                "quota_exceeded", "Resource request exceeds configured capacity", 409
            ) from error
        lifecycle = lifecycle.accepted_at(admission.accepted_at)
        operation = ResourceOperation.provisioning_requested(
            operation_id=uuid4(),
            resource_id=lifecycle.resource.id,
            revision=lifecycle.resource.generation,
            now=admission.accepted_at,
        )
        accepted = await self.repository.accept_database_request(
            actor_id=actor_id,
            lifecycle=lifecycle,
            operation=operation,
            key=idempotency_key,
            request_hash=request_hash,
        )
        return AcceptedDatabaseRequest(accepted.resource_id, accepted.operation_id, accepted.status)
