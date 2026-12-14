from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.errors import DomainError
from hub.domain.services.active_release import ActiveServiceRelease


def _release(*, accepted_at: datetime, deployment_id=None) -> ActiveServiceRelease:
    return ActiveServiceRelease(
        project_id=uuid4(),
        service_id=uuid4(),
        environment_id=uuid4(),
        deployment_id=deployment_id or uuid4(),
        activated_at=accepted_at + timedelta(minutes=1),
        accepted_at=accepted_at,
    )


def test_newer_accepted_deployment_supersedes_current_release() -> None:
    accepted_at = datetime(2026, 12, 14, tzinfo=UTC)
    current = _release(accepted_at=accepted_at)
    candidate = ActiveServiceRelease(
        project_id=current.project_id,
        service_id=current.service_id,
        environment_id=current.environment_id,
        deployment_id=uuid4(),
        activated_at=accepted_at + timedelta(minutes=3),
        accepted_at=accepted_at + timedelta(minutes=2),
    )

    assert candidate.supersedes(current)
    assert not current.supersedes(candidate)


def test_equal_or_older_accepted_deployment_cannot_replace_current_release() -> None:
    accepted_at = datetime(2026, 12, 14, tzinfo=UTC)
    current = _release(accepted_at=accepted_at)
    delayed = ActiveServiceRelease(
        project_id=current.project_id,
        service_id=current.service_id,
        environment_id=current.environment_id,
        deployment_id=uuid4(),
        activated_at=accepted_at + timedelta(minutes=5),
        accepted_at=accepted_at,
    )

    assert not delayed.supersedes(current)


def test_release_comparison_rejects_different_service_environment() -> None:
    current = _release(accepted_at=datetime(2026, 12, 14, tzinfo=UTC))
    candidate = _release(accepted_at=datetime(2026, 12, 15, tzinfo=UTC))

    with pytest.raises(DomainError):
        candidate.supersedes(current)
