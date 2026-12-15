from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.delivery.source_revision import SourceRevision
from hub.domain.errors import DomainError
from hub.domain.source_control.source_preparation import (
    SourceInspection,
    SourcePreparation,
    SourcePreparationStatus,
)

NOW = datetime(2026, 12, 14, tzinfo=UTC)


def _preparation() -> SourcePreparation:
    return SourcePreparation.request(
        preparation_id=uuid4(),
        project_id=uuid4(),
        repository_id=uuid4(),
        requested_ref="main",
        now=NOW,
    )


def _inspection() -> SourceInspection:
    return SourceInspection(
        source_revision=SourceRevision("a" * 40),
        archive_sha256="b" * 64,
        expanded_size_bytes=100,
        application_type="fastapi",
        detected_frameworks=("fastapi",),
        dockerfile_paths=(),
        dependency_manifest_paths=("requirements.txt",),
        ci_workflow_paths=(),
        deployment_configuration_paths=(),
        warnings=(),
        path_lists_truncated=False,
        manifest_scan_limited=False,
    )


def test_source_preparation_is_claimed_then_completes_with_immutable_commit():
    pending = _preparation()
    token = uuid4()
    claimed = pending.claim(token=token, now=NOW, duration=timedelta(minutes=5))
    completed = claimed.succeed(token=token, now=NOW + timedelta(seconds=2), result=_inspection())

    assert claimed.status is SourcePreparationStatus.RUNNING
    assert completed.status is SourcePreparationStatus.SUCCEEDED
    assert completed.result is not None
    assert completed.result.source_revision.commit_sha == "a" * 40
    assert completed.claim_token is None


def test_expired_worker_claim_can_be_reclaimed_and_old_token_is_fenced():
    pending = _preparation()
    old_token, new_token = uuid4(), uuid4()
    claimed = pending.claim(token=old_token, now=NOW, duration=timedelta(seconds=5))
    reclaimed = claimed.claim(
        token=new_token, now=NOW + timedelta(seconds=6), duration=timedelta(minutes=1)
    )

    with pytest.raises(DomainError):
        reclaimed.succeed(token=old_token, now=NOW + timedelta(seconds=7), result=_inspection())

    assert reclaimed.claim_token == new_token
    assert reclaimed.attempts == 2


def test_retry_failure_advances_generation_for_durable_outbox_identity():
    claimed = _preparation().claim(token=uuid4(), now=NOW, duration=timedelta(minutes=5))
    retry = claimed.fail(
        token=claimed.claim_token,  # type: ignore[arg-type]
        now=NOW + timedelta(seconds=1),
        error_code="provider_unavailable",
        retryable=True,
    )

    assert retry.status is SourcePreparationStatus.PENDING
    assert retry.generation == claimed.generation + 1
    assert retry.next_attempt_at > NOW
