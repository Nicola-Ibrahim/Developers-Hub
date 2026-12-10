"""Accept an idempotent temporary database request."""

from dataclasses import dataclass
from typing import ClassVar, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.resources import RequestFingerprint, ResourceRepository
from hub.application.resources.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resources.idempotency import IdempotencyKey
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError, ResourceScopeMismatch
from hub.domain.resources.capacity import ResourceAdmission
from hub.domain.resources.operation import ResourceOperation
from hub.domain.resources.resource import Resource, ResourceName
from hub.domain.resources.specification import ResourceSpecification
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Command, command_handler

__all__ = ["AcceptedDatabaseRequest"]


class AcceptedDatabaseRequest(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    resource_id: UUID
    operation_id: UUID
    status: Literal["pending", "running", "succeeded", "failed", "cancelled"] = "pending"


@dataclass(frozen=True)
class DatabaseRequest:
    environment_id: UUID
    display_name: str
    template_id: str
    version: str
    target_id: str
    size_id: str
    ttl_seconds: int


class RequestDatabaseCommand(BaseModel, Command[AcceptedDatabaseRequest]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.database.request", resource="resource"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    request: DatabaseRequest
    idempotency_key: str


@command_handler(RequestDatabaseCommand)
class RequestDatabaseHandler:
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

    async def execute(self, command: RequestDatabaseCommand) -> AcceptedDatabaseRequest:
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
            return AcceptedDatabaseRequest(
                resource_id=replay.resource_id,
                operation_id=replay.operation_id,
                status=replay.status,
            )
        option = self.catalog.require_option(
            template_id=request.template_id,
            version=request.version,
            target_id=request.target_id,
            size_id=request.size_id,
        )
        if self.installation_id is None:
            raise HubApplicationError(
                "installation_not_configured",
                "Platform installation is not configured",
                kind="unavailable",
            )
        now = await self.repository.current_time()
        resource = Resource.request(
            resource_id=uuid4(),
            project_id=command.project_id,
            environment_id=request.environment_id,
            owner_id=actor_id,
            installation_id=self.installation_id,
            name=ResourceName(request.display_name),
            specification=ResourceSpecification(
                request.template_id,
                request.version,
                request.target_id,
                request.size_id,
                option.size.cpu_millis,
                option.size.memory_bytes,
                option.size.storage_bytes,
                option.size.storage_enforcement,
            ),
            now=now,
            ttl_seconds=request.ttl_seconds,
            max_lifetime_seconds=option.max_lifetime_seconds,
        )
        admission = await self.repository.lock_admission(
            project_id=command.project_id,
            actor_id=actor_id,
            resource=resource,
            key=idempotency_key,
            request_hash=request_hash,
        )
        if not isinstance(admission, ResourceAdmission):
            return AcceptedDatabaseRequest(
                resource_id=admission.resource_id,
                operation_id=admission.operation_id,
                status=admission.status,
            )
        try:
            admission.require_admissible(resource)
        except ResourceScopeMismatch as error:
            raise HubApplicationError(
                "resource_scope_invalid",
                "Resource request is outside the project scope",
                kind="not_found",
            ) from error
        except DomainError as error:
            raise HubApplicationError(
                "quota_exceeded", "Resource request exceeds configured capacity", kind="conflict"
            ) from error
        resource = resource.accepted_at(admission.accepted_at)
        operation = ResourceOperation.provisioning_requested(
            operation_id=uuid4(),
            resource_id=resource.id,
            generation=resource.generation,
            now=admission.accepted_at,
        )
        accepted = await self.repository.accept_database_request(
            actor_id=actor_id,
            resource=resource,
            operation=operation,
            key=idempotency_key,
            request_hash=request_hash,
        )
        return AcceptedDatabaseRequest(
            resource_id=accepted.resource_id,
            operation_id=accepted.operation_id,
            status=accepted.status,
        )
