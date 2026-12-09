"""SQLAlchemy row mapping for the resource aggregate."""

from datetime import UTC, datetime
from typing import cast

from hub.domain.resource_management.lease import ResourceLease
from hub.domain.resource_management.operation import (
    OperationAction,
    OperationStatus,
    ResourceOperation,
)
from hub.domain.resource_management.resource import Resource as DomainResource
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.statuses import DesiredState, ResourceStatus
from hub.infra.persistence.models.resources import Operation, Resource


def resource_operation_from_row(row: Operation) -> ResourceOperation:
    return ResourceOperation(
        id=row.id,
        resource_id=row.resource_id,
        resource_revision=row.resource_revision,
        action=cast(OperationAction, row.action),
        status=cast(OperationStatus, row.status),
        attempts=row.attempts,
        next_attempt_at=row.next_attempt_at,
        deadline_at=row.deadline_at,
        claim_token=row.claim_token,
        claim_expires_at=row.claim_expires_at,
        heartbeat_at=row.heartbeat_at,
        provider_outcome_uncertain=row.provider_outcome_uncertain,
        error_code=row.error_code,
        completed_at=row.completed_at,
    )


def operation_row_from_state(operation: ResourceOperation, *, created_at: datetime) -> Operation:
    return Operation(
        id=operation.id,
        resource_id=operation.resource_id,
        resource_revision=operation.resource_revision,
        action=operation.action,
        status=operation.status,
        attempts=operation.attempts,
        next_attempt_at=operation.next_attempt_at,
        deadline_at=operation.deadline_at,
        claim_token=operation.claim_token,
        claim_expires_at=operation.claim_expires_at,
        heartbeat_at=operation.heartbeat_at,
        provider_outcome_uncertain=operation.provider_outcome_uncertain,
        error_code=operation.error_code,
        completed_at=operation.completed_at,
        created_at=created_at,
    )


def apply_resource_operation(row: Operation, operation: ResourceOperation) -> None:
    row.status = operation.status
    row.attempts = operation.attempts
    row.next_attempt_at = operation.next_attempt_at
    row.claim_token = operation.claim_token
    row.claim_expires_at = operation.claim_expires_at
    row.heartbeat_at = operation.heartbeat_at
    row.provider_outcome_uncertain = operation.provider_outcome_uncertain
    row.error_code = operation.error_code
    row.completed_at = operation.completed_at


def resource_lifecycle_from_row(resource: Resource) -> ResourceLifecycle:
    maximum = int(resource.configuration.get("max_lifetime_seconds", 86400))
    return ResourceLifecycle(
        DomainResource(
            id=resource.id,
            project_id=resource.project_id,
            environment_id=resource.environment_id,
            owner_id=resource.owner_id,
            installation_id=resource.installation_id,
            name=ResourceName(resource.display_name),
            specification=ResourceSpec(
                resource.template_id,
                str(resource.configuration.get("version", "unknown")),
                resource.target_id,
                resource.size_id,
                int(resource.configuration.get("cpu_millis", 0)),
                int(resource.configuration.get("memory_bytes", 0)),
                int(resource.configuration.get("storage_bytes", 0)),
                maximum,
                str(resource.configuration.get("storage_enforcement", "reservation_only")),
            ),
            lease=ResourceLease(
                resource.created_at.astimezone(UTC),
                resource.expires_at.astimezone(UTC),
                maximum,
            ),
            desired_state=DesiredState(resource.desired_state),
            status=ResourceStatus(resource.status),
            revision=resource.revision,
            generation=resource.generation,
            created_at=resource.created_at.astimezone(UTC),
            failure_code=resource.failure_code,
        )
    )


def apply_resource_lifecycle(resource: Resource, lifecycle: ResourceLifecycle) -> None:
    state = lifecycle.resource
    resource.desired_state = state.desired_state.value
    resource.status = state.status.value
    resource.revision = state.revision
    resource.generation = state.generation
    resource.expires_at = state.lease.expires_at
    resource.failure_code = state.failure_code
