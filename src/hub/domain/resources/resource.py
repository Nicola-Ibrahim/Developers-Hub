"""Temporary developer resource aggregate and lifecycle behavior."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from hub.domain.errors import DomainError, TransitionViolation
from hub.domain.resources.lease import LeasePolicy, ResourceLease
from hub.domain.resources.operation import ResourceOperation
from hub.domain.resources.specification import ResourceSpec


class ResourceStatus(StrEnum):
    PENDING = "pending"
    PROVISIONING = "provisioning"
    READY = "ready"
    FAILED = "failed"
    DELETING = "deleting"
    CLEANUP_FAILED = "cleanup_failed"
    DELETED = "deleted"


class DesiredState(StrEnum):
    RUNNING = "running"
    DELETED = "deleted"


class DeletionReason(StrEnum):
    REQUESTED = "requested"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    PR_CLOSED = "pr_closed"
    PROVISION_FAILED = "provision_failed"


@dataclass(frozen=True, slots=True)
class ResourceName:
    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip()
        if not normalized or len(normalized) > 100:
            raise DomainError("Resource name must contain between 1 and 100 characters.")
        object.__setattr__(self, "value", normalized)


@dataclass(frozen=True, slots=True)
class ResourceRevision:
    value: int

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 1:
            raise DomainError("Resource revision must be a positive integer.")


@dataclass(frozen=True, slots=True)
class ResourceFailureResolution:
    resource: "Resource"
    request_deletion: bool


@dataclass(frozen=True, slots=True)
class Resource:
    id: UUID
    project_id: UUID
    environment_id: UUID | None
    owner_id: UUID
    installation_id: UUID
    name: ResourceName
    specification: ResourceSpec
    lease: ResourceLease
    desired_state: DesiredState
    status: ResourceStatus
    revision: int
    generation: int
    created_at: datetime
    failure_code: str | None = None

    def __post_init__(self) -> None:
        if self.revision < 1 or self.generation < 1:
            raise DomainError("Resource revision and generation must be positive.")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise DomainError("Resource creation time must be timezone-aware.")
        if self.created_at != self.lease.created_at:
            raise DomainError("Resource and lease creation times must match.")
        if self.specification.max_lifetime_seconds != self.lease.max_lifetime_seconds:
            raise DomainError("Resource and lease maximum lifetimes must match.")

    @classmethod
    def request(
        cls,
        *,
        resource_id: UUID,
        project_id: UUID,
        environment_id: UUID,
        owner_id: UUID,
        installation_id: UUID,
        name: ResourceName,
        specification: ResourceSpec,
        now: datetime,
        ttl_seconds: int,
    ) -> "Resource":
        policy = LeasePolicy(
            default_ttl_seconds=min(ttl_seconds, specification.max_lifetime_seconds),
            max_lifetime_seconds=specification.max_lifetime_seconds,
        )
        expiry = policy.initial_expiry(now, ttl_seconds)
        return cls(
            id=resource_id,
            project_id=project_id,
            environment_id=environment_id,
            owner_id=owner_id,
            installation_id=installation_id,
            name=name,
            specification=specification,
            lease=ResourceLease(now, expiry, specification.max_lifetime_seconds),
            desired_state=DesiredState.RUNNING,
            status=ResourceStatus.PENDING,
            revision=1,
            generation=1,
            created_at=now,
        )

    def renew(
        self, *, expected_revision: ResourceRevision, requested_expiry: datetime, now: datetime
    ) -> "Resource":
        if self.revision != expected_revision.value:
            raise ResourceRevisionConflict("Resource revision changed.")
        policy = LeasePolicy(
            default_ttl_seconds=min(3600, self.lease.max_lifetime_seconds),
            max_lifetime_seconds=self.lease.max_lifetime_seconds,
        )
        expiry = policy.renewal_expiry(
            created_at=self.created_at,
            current_expiry=self.lease.expires_at,
            requested_expiry=requested_expiry,
            now=now,
            desired_state=self.desired_state,
            status=self.status,
        )
        return replace(
            self,
            lease=replace(self.lease, expires_at=expiry),
            revision=self.revision + 1,
        )

    def accepted_at(self, accepted_at: datetime) -> "Resource":
        """Rebase a validated lease after the quota locks have been acquired."""
        ttl_seconds = int((self.lease.expires_at - self.lease.created_at).total_seconds())
        policy = LeasePolicy(
            default_ttl_seconds=min(ttl_seconds, self.lease.max_lifetime_seconds),
            max_lifetime_seconds=self.lease.max_lifetime_seconds,
        )
        expiry = policy.initial_expiry(accepted_at, ttl_seconds)
        lease = ResourceLease(accepted_at, expiry, self.lease.max_lifetime_seconds)
        return replace(self, lease=lease, created_at=accepted_at)

    def request_deletion(self) -> "Resource":
        if self.desired_state is DesiredState.DELETED:
            return self
        return replace(
            self,
            desired_state=DesiredState.DELETED,
            status=ResourceStatus.DELETING,
            revision=self.revision + 1,
            generation=self.generation + 1,
        )

    @property
    def deletion_generation(self) -> int:
        return self.generation + (self.desired_state is not DesiredState.DELETED)

    def request_deletion_operation(
        self,
        existing: ResourceOperation | None,
        *,
        operation_id: UUID,
        now: datetime,
    ) -> tuple["Resource", ResourceOperation, bool]:
        deleting = self.request_deletion()
        if existing is None:
            operation = ResourceOperation.deletion_requested(
                operation_id=operation_id,
                resource_id=deleting.id,
                generation=deleting.generation,
                now=now,
            )
            return deleting, operation, True
        if (
            existing.resource_id != deleting.id
            or existing.resource_generation != deleting.generation
            or existing.action != "delete"
        ):
            raise DomainError("Deletion operation does not match the resource generation.")
        if existing.status in {"failed", "cancelled"}:
            return deleting, existing.requeue(now), True
        return deleting, existing, False

    def lease_expired(self, now: datetime) -> bool:
        return self.lease.is_expired(now)

    def requires_deletion(self, now: datetime) -> bool:
        return self.desired_state is DesiredState.DELETED or self.lease_expired(now)

    def operation_cancellation_reason(
        self, *, operation_generation: int, now: datetime
    ) -> str | None:
        if self.lease_expired(now):
            return "expired"
        if self.desired_state is DesiredState.DELETED or operation_generation != self.generation:
            return "cancelled"
        return None

    def operation_failed(
        self, operation: ResourceOperation, *, error_code: str
    ) -> ResourceFailureResolution:
        if operation.resource_id != self.id or operation.resource_generation != self.generation:
            raise TransitionViolation("Failed operation does not match the resource generation.")
        if operation.status not in {"pending", "failed"}:
            raise TransitionViolation("Operation failure must be retryable or terminal.")
        if operation.action == "provision" and operation.status == "pending":
            return ResourceFailureResolution(self, request_deletion=False)
        target = (
            ResourceStatus.CLEANUP_FAILED if operation.action == "delete" else ResourceStatus.FAILED
        )
        failed = self.record_status(target)
        failed = replace(failed, failure_code=error_code)
        return ResourceFailureResolution(failed, request_deletion=operation.action == "provision")

    @property
    def can_reconcile(self) -> bool:
        return self.status is ResourceStatus.READY and self.desired_state is DesiredState.RUNNING

    def reopen_cleanup(self) -> "Resource":
        if (
            self.desired_state is not DesiredState.DELETED
            or self.status is not ResourceStatus.DELETED
        ):
            return self
        return replace(
            self,
            status=ResourceStatus.DELETING,
            revision=self.revision + 1,
            generation=self.generation + 1,
        )

    def request_reconciliation(
        self,
        existing: ResourceOperation | None,
        *,
        operation_id: UUID,
        now: datetime,
    ) -> ResourceOperation | None:
        if not self.can_reconcile:
            return None
        if existing is None:
            return ResourceOperation.reconciliation_requested(
                operation_id=operation_id,
                resource_id=self.id,
                generation=self.generation,
                now=now,
            )
        if (
            existing.action != "reconcile"
            or existing.resource_id != self.id
            or existing.resource_generation != self.generation
        ):
            raise DomainError("Reconciliation operation does not match the resource generation.")
        if existing.status in {"succeeded", "failed"}:
            return existing.requeue_reconciliation(now)
        return None

    def record_status(
        self,
        target: ResourceStatus,
        *,
        deletion_confirmed: bool = False,
        outstanding_provider_operations: bool = True,
    ) -> "Resource":
        status = transition_status(
            self.status,
            target,
            desired_state=self.desired_state,
            deletion_confirmed=deletion_confirmed,
            outstanding_provider_operations=outstanding_provider_operations,
        )
        return replace(self, status=status)

    def require_connection(self, now: datetime) -> None:
        if (
            self.status is not ResourceStatus.READY
            or self.desired_state is not DesiredState.RUNNING
            or self.lease.is_expired(now)
        ):
            raise DomainError("Resource connection is not available.")


class ResourceRevisionConflict(DomainError):
    code = "resource_revision_conflict"


_ALLOWED_TRANSITIONS: dict[ResourceStatus, frozenset[ResourceStatus]] = {
    ResourceStatus.PENDING: frozenset(
        {ResourceStatus.PROVISIONING, ResourceStatus.FAILED, ResourceStatus.DELETING}
    ),
    ResourceStatus.PROVISIONING: frozenset(
        {ResourceStatus.READY, ResourceStatus.FAILED, ResourceStatus.DELETING}
    ),
    ResourceStatus.READY: frozenset({ResourceStatus.FAILED, ResourceStatus.DELETING}),
    ResourceStatus.FAILED: frozenset({ResourceStatus.DELETING}),
    ResourceStatus.DELETING: frozenset({ResourceStatus.CLEANUP_FAILED, ResourceStatus.DELETED}),
    ResourceStatus.CLEANUP_FAILED: frozenset({ResourceStatus.DELETING}),
    ResourceStatus.DELETED: frozenset({ResourceStatus.DELETING}),
}


def transition_status(
    current: ResourceStatus,
    target: ResourceStatus,
    *,
    desired_state: DesiredState,
    deletion_confirmed: bool = False,
    outstanding_provider_operations: bool = True,
) -> ResourceStatus:
    if desired_state is DesiredState.DELETED and target not in {
        ResourceStatus.DELETING,
        ResourceStatus.CLEANUP_FAILED,
        ResourceStatus.DELETED,
    }:
        raise TransitionViolation(
            "A resource marked for deletion can only progress through cleanup."
        )
    if target is ResourceStatus.DELETED and desired_state is not DesiredState.DELETED:
        raise TransitionViolation("A resource must be marked for deletion before it is deleted.")
    if target is ResourceStatus.DELETED:
        if not deletion_confirmed:
            raise TransitionViolation(
                "A resource can be marked deleted only after provider absence is confirmed."
            )
        if outstanding_provider_operations:
            raise TransitionViolation(
                "A resource cannot be marked deleted while provider operations are unresolved."
            )
    if current == target:
        return current
    if target not in _ALLOWED_TRANSITIONS[current]:
        raise TransitionViolation(
            f"Transition from {current.value} to {target.value} is not allowed."
        )
    return target
