from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.errors import TransitionViolation
from hub.domain.resource_management.operation import OperationRetryPolicy, ResourceOperation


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
