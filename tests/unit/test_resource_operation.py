from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.errors import TransitionViolation
from hub.domain.resource_management.lease import ResourceLease
from hub.domain.resource_management.operation import OperationRetryPolicy, ResourceOperation
from hub.domain.resource_management.resource import Resource
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.statuses import DesiredState, ResourceStatus


def operation(action="provision", now=None) -> ResourceOperation:
    now = now or datetime.now(UTC)
    return ResourceOperation(
        id=uuid4(),
        resource_id=uuid4(),
        resource_revision=1,
        action=action,
        status="pending",
        attempts=0,
        next_attempt_at=now,
        deadline_at=now + timedelta(minutes=5),
    )


def test_operation_claim_and_heartbeat_are_fenced_by_token():
    now = datetime.now(UTC)
    initial = operation(now=now)
    token = uuid4()
    claimed = initial.claim(token=token, now=now, duration=timedelta(seconds=30))

    assert claimed.status == "running"
    assert claimed.attempts == 1
    assert claimed.provider_outcome_uncertain
    assert claimed.is_due(claimed.claim_expires_at + timedelta(seconds=1))
    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        claimed.heartbeat(token=uuid4(), now=now, duration=timedelta(seconds=30))


def test_provisioning_failure_applies_domain_retry_schedule():
    now = datetime.now(UTC)
    claimed = operation(now=now).claim(token=uuid4(), now=now, duration=timedelta(seconds=30))

    retry = claimed.fail(
        now=now,
        error_code="provider_unavailable",
        uncertain=True,
        retry_policy=OperationRetryPolicy(),
    )

    assert retry.status == "pending"
    assert retry.next_attempt_at == now + timedelta(seconds=2)
    assert retry.provider_outcome_uncertain
    assert retry.error_code == "provider_unavailable"


def test_deletion_operation_retries_and_completion_clears_uncertainty():
    now = datetime.now(UTC)
    claimed = operation("delete", now).claim(token=uuid4(), now=now, duration=timedelta(seconds=30))
    retry = claimed.fail(
        now=now,
        error_code="provider_unavailable",
        uncertain=True,
        retry_policy=OperationRetryPolicy(),
    )
    next_claim = retry.claim(
        token=uuid4(), now=retry.next_attempt_at, duration=timedelta(seconds=30)
    )
    completed = next_claim.complete(retry.next_attempt_at)

    assert retry.status == "pending"
    assert completed.status == "succeeded"
    assert not completed.provider_outcome_uncertain


def test_failed_operation_requeue_clears_claim_and_completion_state():
    now = datetime.now(UTC)
    failed = (
        operation(now=now)
        .claim(token=uuid4(), now=now, duration=timedelta(seconds=30))
        .reject_before_execution(now=now, error_code="credential_missing")
    )

    pending = failed.requeue(now + timedelta(seconds=1))

    assert pending.status == "pending"
    assert pending.error_code is None
    assert pending.completed_at is None
    assert pending.claim_token is None


def test_operation_credential_initialization_is_restricted_to_first_provision_attempt():
    pending = operation()
    assert pending.can_initialize_credentials(resource_status="pending")
    assert not pending.can_initialize_credentials(resource_status="ready")
    claimed = pending.claim(
        token=uuid4(), now=pending.next_attempt_at, duration=timedelta(seconds=30)
    )
    assert not claimed.can_initialize_credentials(resource_status="provisioning")


def test_reconciliation_creation_and_requeue_use_domain_policy():
    now = datetime.now(UTC)
    requested = ResourceOperation.reconciliation_requested(
        operation_id=uuid4(), resource_id=uuid4(), revision=1, now=now
    )
    assert requested.action == "reconcile"
    assert requested.deadline_at == now + timedelta(minutes=5)
    completed = requested.claim(token=uuid4(), now=now, duration=timedelta(seconds=30)).complete(
        now
    )
    requeued = completed.requeue_reconciliation(now + timedelta(minutes=1))
    assert requeued.status == "pending"
    assert requeued.next_attempt_at == now + timedelta(minutes=1)


def test_lifecycle_centralizes_worker_generation_expiry_and_reconcile_decisions():
    now = datetime.now(UTC)
    resource_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    lifecycle = ResourceLifecycle(
        Resource(
            id=resource_id,
            project_id=project_id,
            environment_id=uuid4(),
            owner_id=user_id,
            installation_id=uuid4(),
            name=ResourceName("test-db"),
            specification=ResourceSpec("postgres", "16", "local", "small"),
            lease=ResourceLease(now - timedelta(minutes=1), now + timedelta(hours=1), 7200),
            desired_state=DesiredState.RUNNING,
            status=ResourceStatus.READY,
            revision=1,
            generation=3,
            created_at=now - timedelta(minutes=1),
        )
    )
    assert lifecycle.operation_cancellation_reason(operation_revision=3, now=now) is None
    assert lifecycle.operation_cancellation_reason(operation_revision=2, now=now) == "cancelled"
    assert lifecycle.can_reconcile
    assert (
        lifecycle.operation_cancellation_reason(operation_revision=3, now=now + timedelta(hours=2))
        == "expired"
    )
