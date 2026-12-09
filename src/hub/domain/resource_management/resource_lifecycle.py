"""Aggregate root for a temporary resource and its lease/state transitions."""

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from hub.domain.errors import DomainError, TransitionViolation
from hub.domain.resource_management.lease import LeasePolicy, ResourceLease
from hub.domain.resource_management.operation import ResourceOperation
from hub.domain.resource_management.resource import Resource
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.revision import ResourceRevision
from hub.domain.resource_management.statuses import DesiredState, ResourceStatus


@dataclass(frozen=True, slots=True)
class OperationFailureResolution:
    lifecycle: "ResourceLifecycle"
    request_deletion: bool


@dataclass(frozen=True, slots=True)
class ResourceLifecycle:
    resource: Resource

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
        max_lifetime_seconds: int,
    ) -> "ResourceLifecycle":
        expiry = LeasePolicy(max_lifetime_seconds).initial_expiry(now, ttl_seconds)
        return cls(
            Resource(
                id=resource_id,
                project_id=project_id,
                environment_id=environment_id,
                owner_id=owner_id,
                installation_id=installation_id,
                name=name,
                specification=specification,
                lease=ResourceLease(now, expiry, max_lifetime_seconds),
                desired_state=DesiredState.RUNNING,
                status=ResourceStatus.PENDING,
                revision=1,
                generation=1,
                created_at=now,
            )
        )

    def renew(
        self, *, expected_revision: ResourceRevision, requested_expiry: datetime, now: datetime
    ) -> "ResourceLifecycle":
        current = self.resource
        if current.revision != expected_revision.value:
            raise DomainError("Resource revision changed.")
        expiry = LeasePolicy(current.lease.max_lifetime_seconds).renewal_expiry(
            created_at=current.created_at,
            current_expiry=current.lease.expires_at,
            requested_expiry=requested_expiry,
            now=now,
            desired_state=current.desired_state,
            status=current.status,
        )
        return ResourceLifecycle(
            replace(
                current,
                lease=replace(current.lease, expires_at=expiry),
                revision=current.revision + 1,
            )
        )

    def accepted_at(self, accepted_at: datetime) -> "ResourceLifecycle":
        """Rebase the validated lease after waiting for atomic capacity locks."""
        resource = self.resource
        ttl_seconds = int((resource.lease.expires_at - resource.lease.created_at).total_seconds())
        expiry = LeasePolicy(resource.lease.max_lifetime_seconds).initial_expiry(
            accepted_at, ttl_seconds
        )
        return ResourceLifecycle(
            replace(
                resource,
                lease=ResourceLease(accepted_at, expiry, resource.lease.max_lifetime_seconds),
                created_at=accepted_at,
            )
        )

    def request_deletion(self) -> "ResourceLifecycle":
        current = self.resource
        if current.desired_state is DesiredState.DELETED:
            return self
        return ResourceLifecycle(
            replace(
                current,
                desired_state=DesiredState.DELETED,
                status=ResourceStatus.DELETING,
                revision=current.revision + 1,
                generation=current.generation + 1,
            )
        )

    def request_deletion_operation(
        self,
        existing: ResourceOperation | None,
        *,
        operation_id: UUID,
        now: datetime,
    ) -> tuple["ResourceLifecycle", ResourceOperation, bool]:
        """Plan the deletion transition and whether its durable work must be enqueued."""
        deleting = self.request_deletion()
        if existing is None:
            operation = ResourceOperation.deletion_requested(
                operation_id=operation_id,
                resource_id=deleting.resource.id,
                revision=deleting.resource.generation,
                now=now,
            )
            return deleting, operation, True
        if (
            existing.resource_id != deleting.resource.id
            or existing.resource_revision != deleting.resource.generation
            or existing.action != "delete"
        ):
            raise DomainError("Deletion operation does not match the resource lifecycle.")
        if existing.status in {"failed", "cancelled"}:
            return deleting, existing.requeue(now), True
        return deleting, existing, False

    def lease_expired(self, now: datetime) -> bool:
        if now.tzinfo is None:
            raise DomainError("Current time must be timezone-aware.")
        return self.resource.lease.expires_at <= now

    def requires_deletion(self, now: datetime) -> bool:
        return self.resource.desired_state is DesiredState.DELETED or self.lease_expired(now)

    def operation_cancellation_reason(
        self, *, operation_revision: int, now: datetime
    ) -> str | None:
        if self.lease_expired(now):
            return "expired"
        if (
            self.resource.desired_state is DesiredState.DELETED
            or operation_revision != self.resource.generation
        ):
            return "cancelled"
        return None

    def operation_failed(
        self, operation: ResourceOperation, *, error_code: str
    ) -> OperationFailureResolution:
        if (
            operation.resource_id != self.resource.id
            or operation.resource_revision != self.resource.generation
        ):
            raise TransitionViolation("Failed operation does not match the resource generation.")
        if operation.status not in {"pending", "failed"}:
            raise TransitionViolation("Operation failure must be retryable or terminal.")
        if operation.action == "provision" and operation.status == "pending":
            return OperationFailureResolution(self, request_deletion=False)
        target = (
            ResourceStatus.CLEANUP_FAILED if operation.action == "delete" else ResourceStatus.FAILED
        )
        failed = self.record_status(target)
        failed = ResourceLifecycle(replace(failed.resource, failure_code=error_code))
        return OperationFailureResolution(
            failed,
            request_deletion=operation.action == "provision",
        )

    @property
    def can_reconcile(self) -> bool:
        return (
            self.resource.status is ResourceStatus.READY
            and self.resource.desired_state is DesiredState.RUNNING
        )

    def reopen_cleanup(self) -> "ResourceLifecycle":
        resource = self.resource
        if (
            resource.desired_state is not DesiredState.DELETED
            or resource.status is not ResourceStatus.DELETED
        ):
            return self
        return ResourceLifecycle(
            replace(
                resource,
                status=ResourceStatus.DELETING,
                revision=resource.revision + 1,
                generation=resource.generation + 1,
            )
        )

    def request_reconciliation(
        self,
        existing: ResourceOperation | None,
        *,
        operation_id: UUID,
        now: datetime,
    ) -> ResourceOperation | None:
        """Return durable reconciliation work only when this lifecycle needs it."""
        if not self.can_reconcile:
            return None
        if existing is None:
            return ResourceOperation.reconciliation_requested(
                operation_id=operation_id,
                resource_id=self.resource.id,
                revision=self.resource.generation,
                now=now,
            )
        if (
            existing.action != "reconcile"
            or existing.resource_id != self.resource.id
            or existing.resource_revision != self.resource.generation
        ):
            raise DomainError("Reconciliation operation does not match the resource lifecycle.")
        if existing.status in {"succeeded", "failed"}:
            return existing.requeue_reconciliation(now)
        return None

    def record_status(
        self,
        target: ResourceStatus,
        *,
        deletion_confirmed: bool = False,
        outstanding_provider_operations: bool = True,
    ) -> "ResourceLifecycle":
        status = transition_status(
            self.resource.status,
            target,
            desired_state=self.resource.desired_state,
            deletion_confirmed=deletion_confirmed,
            outstanding_provider_operations=outstanding_provider_operations,
        )
        return ResourceLifecycle(replace(self.resource, status=status))

    def require_connection(self, now: datetime) -> None:
        resource = self.resource
        if (
            resource.status is not ResourceStatus.READY
            or resource.desired_state is not DesiredState.RUNNING
            or resource.lease.expires_at <= now
        ):
            raise DomainError("Resource connection is not available.")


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
    # A reconciler may discover an anomalous late object. It must reopen cleanup.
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
    """Validate and return a new observed status.

    The caller must pass ``deletion_confirmed=True`` only after the provider has
    verified absence of all resource-owned objects and access. The default assumes
    provider operations may still be outstanding; callers may clear that condition
    only after those operations have been resolved.
    """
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
