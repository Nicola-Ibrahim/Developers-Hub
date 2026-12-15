from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.errors import DomainError, TransitionViolation
from hub.domain.resources.lease import ResourceLease
from hub.domain.resources.operation import OperationRetryPolicy, ResourceOperation
from hub.domain.resources.resource import (
    DeletionReason,
    DesiredState,
    Resource,
    ResourceEndpoint,
    ResourceName,
    ResourceStatus,
)
from hub.domain.resources.specification import DatabaseSpecification


def operation(action="provision", now=None) -> ResourceOperation:
    now = now or datetime.now(UTC)
    return ResourceOperation(
        id=uuid4(),
        resource_id=uuid4(),
        resource_generation=1,
        action=action,
        status="pending",
        attempts=0,
        next_attempt_at=now,
        deadline_at=now + timedelta(minutes=5),
    )


def resource(*, desired=DesiredState.RUNNING, status=ResourceStatus.READY) -> Resource:
    now = datetime.now(UTC)
    return Resource(
        id=uuid4(),
        project_id=uuid4(),
        environment_id=uuid4(),
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName("test-db"),
        specification=DatabaseSpecification(
            "postgres", "16", "local", "small", 500, 512 * 1024**2, 1024**3
        ),
        lease=ResourceLease(now, now + timedelta(hours=1), 7200),
        desired_state=desired,
        status=status,
        revision=1,
        generation=1,
        failure_code=(
            "provider_failure"
            if status in {ResourceStatus.FAILED, ResourceStatus.CLEANUP_FAILED}
            else None
        ),
        endpoint=ResourceEndpoint("127.0.0.1", 5432) if status is ResourceStatus.READY else None,
    )


def test_resource_rejects_impossible_desired_and_observed_states():
    with pytest.raises(DomainError, match="states are inconsistent"):
        resource(desired=DesiredState.DELETED, status=ResourceStatus.READY)
    with pytest.raises(DomainError, match="states are inconsistent"):
        resource(desired=DesiredState.RUNNING, status=ResourceStatus.CLEANUP_FAILED)
    with pytest.raises(DomainError, match="deletion time"):
        replace(
            resource(),
            desired_state=DesiredState.DELETED,
            status=ResourceStatus.DELETED,
        )


def test_resource_deletion_requires_confirmed_provider_absence_and_no_outstanding_work():
    deleting = resource(status=ResourceStatus.PENDING).request_deletion()
    now = deleting.created_at + timedelta(seconds=1)
    with pytest.raises(TransitionViolation, match="requires confirmed absence"):
        deleting.confirm_deletion(
            now=now, provider_absent=False, outstanding_provider_operations=False
        )
    with pytest.raises(TransitionViolation, match="requires confirmed absence"):
        deleting.confirm_deletion(
            now=now, provider_absent=True, outstanding_provider_operations=True
        )
    deleted = deleting.confirm_deletion(
        now=now, provider_absent=True, outstanding_provider_operations=False
    )
    assert deleted.status is ResourceStatus.DELETED
    assert deleted.deleted_at == now
    with pytest.raises(DomainError, match="cannot retain an active failure code"):
        replace(deleted, failure_code="provider_failure")


def test_resource_rejects_non_uuid_owner_references():
    valid = resource()
    with pytest.raises(DomainError, match="ownership references"):
        replace(valid, owner_id="not-a-uuid")


def test_resource_failure_states_require_reason_and_cannot_use_generic_status_transition():
    pending = resource(status=ResourceStatus.PENDING)
    with pytest.raises(DomainError, match="must include a failure code"):
        replace(pending, status=ResourceStatus.FAILED)
    with pytest.raises(TransitionViolation, match="Use failure behavior"):
        pending.record_status(ResourceStatus.FAILED)
    with pytest.raises(DomainError, match="failure code"):
        pending.reject_provisioning("SourceControlProvider Failure")

    failed = pending.reject_provisioning("provider_failure")
    assert failed.status is ResourceStatus.FAILED
    assert failed.failure_code == "provider_failure"


def test_cleanup_failure_records_reason_and_retry_can_return_to_deleting():
    deleting = resource(status=ResourceStatus.PENDING).request_deletion()
    failed = deleting.record_cleanup_failure("provider_unavailable")
    assert failed.status is ResourceStatus.CLEANUP_FAILED
    assert failed.failure_code == "provider_unavailable"
    assert failed.request_deletion().status is ResourceStatus.DELETING


def test_ready_resource_requires_a_valid_endpoint():
    with pytest.raises(DomainError, match="endpoint is invalid"):
        ResourceEndpoint("db.internal:5432", 70000)
    with pytest.raises(DomainError, match="endpoint is invalid"):
        ResourceEndpoint("db.internal;DROP TABLE users", 5432)
    assert ResourceEndpoint("2001:db8::1", 5432).host == "2001:db8::1"
    with pytest.raises(DomainError, match="exactly one active endpoint"):
        replace(resource(), endpoint=None)


def test_resource_endpoint_is_validated_and_only_ready_resources_have_one():
    with pytest.raises(DomainError, match="endpoint is invalid"):
        ResourceEndpoint("db.internal:5432", 70000)
    with pytest.raises(DomainError, match="exactly one active endpoint"):
        resource(status=ResourceStatus.READY).__class__(
            **{
                field: getattr(resource(status=ResourceStatus.READY), field)
                for field in Resource.__dataclass_fields__
                if field != "endpoint"
            },
            endpoint=None,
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
    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        claimed.heartbeat(token=token, now=now, duration=30)  # type: ignore[arg-type]


def test_operation_rejects_invalid_status_and_incomplete_claim_metadata():
    now = datetime.now(UTC)
    with pytest.raises(DomainError, match="action or status"):
        replace(operation(now=now), status="finished")
    with pytest.raises(DomainError, match="complete"):
        replace(operation(now=now), status="running", claim_token=uuid4())
    with pytest.raises(DomainError, match="cannot retain an active claim"):
        replace(
            operation(now=now),
            status="pending",
            claim_token=uuid4(),
            claim_expires_at=now + timedelta(seconds=10),
            heartbeat_at=now,
        )


def test_expired_or_stale_claim_cannot_complete_operation():
    now = datetime.now(UTC)
    token = uuid4()
    claimed = operation(now=now).claim(token=token, now=now, duration=timedelta(seconds=1))

    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        claimed.complete(token=token, now=now + timedelta(seconds=1))
    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        claimed.complete(token=uuid4(), now=now)


def test_operation_timestamps_are_aware_monotonic_and_claims_expire_at_deadline():
    now = datetime.now(UTC)
    token = uuid4()
    claimed = operation(now=now).claim(token=token, now=now, duration=timedelta(seconds=30))
    with pytest.raises(DomainError, match="timezone-aware"):
        claimed.heartbeat(token=token, now=datetime.now(), duration=timedelta(seconds=30))
    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        claimed.heartbeat(
            token=token, now=now - timedelta(seconds=1), duration=timedelta(seconds=30)
        )


def test_non_deletion_heartbeat_cannot_extend_claim_past_operation_deadline():
    now = datetime.now(UTC)
    deadline = now + timedelta(minutes=5)
    token = uuid4()
    claimed = operation(now=now).claim(
        token=token,
        now=now,
        duration=timedelta(minutes=4, seconds=50),
    )

    renewed = claimed.heartbeat(
        token=token,
        now=now + timedelta(minutes=4, seconds=30),
        duration=timedelta(minutes=1),
    )

    assert renewed.claim_expires_at == deadline
    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        renewed.heartbeat(token=token, now=deadline, duration=timedelta(seconds=30))
    with pytest.raises(TransitionViolation, match="claim is no longer active"):
        renewed.complete(token=token, now=deadline)


def test_deletion_heartbeat_can_continue_past_its_operation_deadline():
    now = datetime.now(UTC)
    deadline = now + timedelta(minutes=5)
    token = uuid4()
    claimed = operation(action="delete", now=now).claim(
        token=token, now=now, duration=timedelta(seconds=30)
    )

    renewed = claimed.heartbeat(
        token=token,
        now=now + timedelta(seconds=10),
        duration=timedelta(minutes=10),
    )

    assert renewed.claim_expires_at == now + timedelta(minutes=10, seconds=10)
    assert renewed.claim_expires_at > deadline
    with pytest.raises(TransitionViolation, match="deadline has expired"):
        operation(now=now).claim(
            token=uuid4(), now=now + timedelta(minutes=5), duration=timedelta(seconds=30)
        )


def test_failed_operation_requires_a_stable_error_code():
    with pytest.raises(DomainError, match="error code"):
        replace(
            operation(),
            status="failed",
            completed_at=datetime.now(UTC),
        )


def test_operation_deadline_expiration_is_terminal_and_delete_is_not_expired():
    now = datetime.now(UTC)
    pending = operation(now=now)
    expired = pending.expire_before_execution(pending.deadline_at)
    assert expired.status == "failed"
    assert expired.error_code == "deadline_exceeded"
    assert expired.completed_at == pending.deadline_at

    deletion = operation(action="delete", now=now)
    with pytest.raises(TransitionViolation, match="deadline expiration"):
        deletion.expire_before_execution(deletion.deadline_at)


def test_provisioning_failure_applies_domain_retry_schedule():
    now = datetime.now(UTC)
    token = uuid4()
    claimed = operation(now=now).claim(token=token, now=now, duration=timedelta(seconds=30))

    retry = claimed.fail(
        token=token,
        now=now,
        error_code="provider_unavailable",
        uncertain=True,
        retry_policy=OperationRetryPolicy(),
    )

    assert retry.status == "pending"
    assert retry.next_attempt_at == now + timedelta(seconds=2)
    assert retry.provider_outcome_uncertain
    assert retry.error_code == "provider_unavailable"


def test_provisioning_retry_is_not_scheduled_at_or_after_operation_deadline():
    now = datetime.now(UTC)
    initial = operation(now=now)
    token = uuid4()
    claimed = initial.claim(token=token, now=now, duration=timedelta(minutes=10))
    failure_time = initial.deadline_at - timedelta(seconds=1)

    failed = claimed.fail(
        token=token,
        now=failure_time,
        error_code="provider_unavailable",
        uncertain=True,
        retry_policy=OperationRetryPolicy(),
    )

    assert failed.status == "failed"
    assert failed.completed_at == failure_time


def test_deletion_operation_retries_and_completion_clears_uncertainty():
    now = datetime.now(UTC)
    token = uuid4()
    claimed = operation("delete", now).claim(token=token, now=now, duration=timedelta(seconds=30))
    retry = claimed.fail(
        token=token,
        now=now,
        error_code="provider_unavailable",
        uncertain=True,
        retry_policy=OperationRetryPolicy(),
    )
    next_claim = retry.claim(
        token=uuid4(), now=retry.next_attempt_at, duration=timedelta(seconds=30)
    )
    completed = next_claim.complete(token=next_claim.claim_token, now=retry.next_attempt_at)

    assert retry.status == "pending"
    assert completed.status == "succeeded"
    assert not completed.provider_outcome_uncertain


def test_confirmed_provider_success_cancellation_clears_outcome_uncertainty():
    now = datetime.now(UTC)
    claimed = operation(now=now).claim(token=uuid4(), now=now, duration=timedelta(seconds=30))

    cancelled = claimed.cancel(now, provider_outcome_uncertain=False)

    assert cancelled.status == "cancelled"
    assert not cancelled.provider_outcome_uncertain


def test_deletion_resolution_defers_until_absence_and_uncertainty_are_cleared():
    now = datetime.now(UTC)
    token = uuid4()
    claimed = operation("delete", now).claim(token=token, now=now, duration=timedelta(seconds=30))

    with pytest.raises(DomainError, match="boolean facts"):
        claimed.resolve_deletion(
            token=token,
            now=now,
            provider_absent=1,  # type: ignore[arg-type]
            outstanding_provider_operation=False,
        )

    incomplete = claimed.resolve_deletion(
        token=token, now=now, provider_absent=False, outstanding_provider_operation=False
    )
    assert not incomplete.confirmed
    assert incomplete.error_code == "cleanup_incomplete"
    assert incomplete.operation.status == "pending"

    next_claim = incomplete.operation.claim(
        token=uuid4(), now=incomplete.operation.next_attempt_at, duration=timedelta(seconds=30)
    )
    uncertain = next_claim.resolve_deletion(
        token=next_claim.claim_token,
        now=next_claim.next_attempt_at,
        provider_absent=True,
        outstanding_provider_operation=True,
    )
    assert not uncertain.confirmed
    assert uncertain.error_code == "provider_outcome_unknown"

    final_claim = uncertain.operation.claim(
        token=uuid4(), now=uncertain.operation.next_attempt_at, duration=timedelta(seconds=30)
    )
    confirmed = final_claim.resolve_deletion(
        token=final_claim.claim_token,
        now=final_claim.next_attempt_at,
        provider_absent=True,
        outstanding_provider_operation=False,
    )
    assert confirmed.confirmed
    assert confirmed.operation.status == "succeeded"
    assert not confirmed.operation.provider_outcome_uncertain


def test_failed_operation_requeue_clears_claim_and_completion_state():
    now = datetime.now(UTC)
    failed = operation(now=now).reject_before_execution(now=now, error_code="credential_missing")

    pending = failed.requeue(now + timedelta(seconds=1))

    assert pending.status == "pending"
    assert pending.error_code is None
    assert pending.completed_at is None
    assert pending.claim_token is None


def test_non_deletion_operation_cannot_be_requeued_after_its_deadline():
    now = datetime.now(UTC)
    failed = operation(now=now).reject_before_execution(now=now, error_code="source_unavailable")

    with pytest.raises(TransitionViolation, match="after its deadline"):
        failed.requeue(failed.deadline_at)


def test_deletion_operation_can_be_requeued_after_its_deadline_for_cleanup():
    now = datetime.now(UTC)
    deletion = operation(action="delete", now=now).reject_before_execution(
        now=now, error_code="cleanup_unavailable"
    )

    requeued = deletion.requeue(deletion.deadline_at + timedelta(seconds=1))

    assert requeued.action == "delete"
    assert requeued.status == "pending"


def test_expired_running_operation_can_fail_after_its_deadline_without_dropping_uncertainty():
    now = datetime.now(UTC)
    pending = operation(now=now)
    claimed = pending.claim(token=uuid4(), now=now, duration=timedelta(seconds=30))
    expired_at = max(claimed.claim_expires_at, claimed.deadline_at) + timedelta(seconds=1)

    failed = claimed.expire_after_claim(expired_at)

    assert failed.status == "failed"
    assert failed.error_code == "deadline_exceeded"
    assert failed.provider_outcome_uncertain
    assert failed.claim_token is None
    assert failed.claim_expires_at is None
    assert failed.heartbeat_at is None
    with pytest.raises(TransitionViolation, match="not eligible"):
        claimed.expire_after_claim(claimed.claim_expires_at - timedelta(seconds=1))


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
        operation_id=uuid4(), resource_id=uuid4(), generation=1, now=now
    )
    assert requested.action == "reconcile"
    assert requested.deadline_at == now + timedelta(minutes=5)
    token = uuid4()
    completed = requested.claim(token=token, now=now, duration=timedelta(seconds=30)).complete(
        token=token, now=now
    )
    requeued = completed.requeue_reconciliation(now + timedelta(minutes=1))
    assert requeued.status == "pending"
    assert requeued.next_attempt_at == now + timedelta(minutes=1)
    assert requeued.claim_token is None
    assert requeued.claim_expires_at is None
    assert requeued.heartbeat_at is None


def test_provisioning_deadline_uses_explicit_target_timeout_with_bounded_domain_policy():
    now = datetime.now(UTC)
    requested = ResourceOperation.provisioning_requested(
        operation_id=uuid4(),
        resource_id=uuid4(),
        generation=1,
        now=now,
        timeout=timedelta(hours=2),
    )

    assert requested.deadline_at == now + timedelta(hours=2)
    with pytest.raises(DomainError, match="timeout"):
        ResourceOperation.provisioning_requested(
            operation_id=uuid4(),
            resource_id=uuid4(),
            generation=1,
            now=now,
            timeout=timedelta(hours=2, seconds=1),
        )


def test_lifecycle_centralizes_worker_generation_expiry_and_reconcile_decisions():
    now = datetime.now(UTC)
    resource_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    lifecycle = Resource(
        id=resource_id,
        project_id=project_id,
        environment_id=uuid4(),
        owner_id=user_id,
        installation_id=uuid4(),
        name=ResourceName("test-db"),
        specification=DatabaseSpecification(
            "postgres", "16", "local", "small", 500, 512 * 1024**2, 1024**3
        ),
        lease=ResourceLease(now - timedelta(minutes=1), now + timedelta(hours=1), 7200),
        desired_state=DesiredState.RUNNING,
        status=ResourceStatus.READY,
        revision=1,
        generation=3,
        endpoint=ResourceEndpoint("127.0.0.1", 5432),
    )
    assert lifecycle.operation_cancellation_reason(operation_generation=3, now=now) is None
    assert (
        lifecycle.operation_cancellation_reason(operation_generation=2, now=now)
        is DeletionReason.CANCELLED
    )
    assert lifecycle.can_reconcile
    assert (
        lifecycle.operation_cancellation_reason(
            operation_generation=3, now=now + timedelta(hours=2)
        )
        is DeletionReason.EXPIRED
    )


def test_lifecycle_decides_failure_state_and_provision_cleanup_intent():
    now = datetime.now(UTC)
    resource_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    lifecycle = Resource(
        id=resource_id,
        project_id=project_id,
        environment_id=uuid4(),
        owner_id=user_id,
        installation_id=uuid4(),
        name=ResourceName("test-db"),
        specification=DatabaseSpecification(
            "postgres", "16", "local", "small", 500, 512 * 1024**2, 1024**3
        ),
        lease=ResourceLease(now, now + timedelta(hours=1), 7200),
        desired_state=DesiredState.RUNNING,
        status=ResourceStatus.READY,
        revision=1,
        generation=3,
        endpoint=ResourceEndpoint("127.0.0.1", 5432),
    )
    failed_provision = replace(
        operation("provision", now),
        resource_id=resource_id,
        resource_generation=3,
        status="failed",
        completed_at=now,
        error_code="provider_failure",
    )

    resolution = lifecycle.operation_failed(failed_provision, error_code="provider_failure")

    assert resolution.resource.status is ResourceStatus.FAILED
    assert resolution.resource.failure_code == "provider_failure"
    assert resolution.request_deletion

    retrying_provision = replace(failed_provision, status="pending", completed_at=None)
    retry_resolution = lifecycle.operation_failed(
        retrying_provision, error_code="provider_unavailable"
    )
    assert retry_resolution.resource == lifecycle
    assert not retry_resolution.request_deletion
