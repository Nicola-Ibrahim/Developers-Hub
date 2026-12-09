import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.resource_management.delete_database.command import DeleteDatabaseCommand
from hub.application.resource_management.delete_database.handler import (
    DeleteTemporaryDatabaseHandler,
)
from hub.application.resource_management.renew_lease.command import RenewDatabaseCommand
from hub.application.resource_management.renew_lease.handler import (
    RenewDatabaseLeaseHandler,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.resource_management.operation import AcceptedResourceRequest
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.revision import ResourceRevision


def _lifecycle(now: datetime) -> ResourceLifecycle:
    return ResourceLifecycle.request(
        resource_id=uuid4(),
        project_id=uuid4(),
        environment_id=uuid4(),
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName("feature-db"),
        specification=ResourceSpec("postgres", "16", "local", "small"),
        now=now,
        ttl_seconds=1800,
        max_lifetime_seconds=7200,
    )


def test_lease_renewal_orchestrates_domain_transition_and_persistence() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    user_id = uuid4()
    repository = AsyncMock()
    repository.load_lifecycle_for_update.return_value = lifecycle
    repository.current_time.return_value = now + timedelta(minutes=5)
    repository.save_renewal.return_value = "saved-snapshot"
    command = RenewDatabaseCommand(
        actor_id=user_id,
        project_id=lifecycle.resource.project_id,
        resource_id=lifecycle.resource.id,
        expected_revision=1,
        expires_at=now + timedelta(hours=1),
    )

    result = asyncio.run(RenewDatabaseLeaseHandler(repository).execute(command))

    assert result == "saved-snapshot"
    renewed = repository.save_renewal.await_args.args[0]
    assert renewed.resource.revision == 2
    assert renewed.resource.lease.expires_at == now + timedelta(hours=1)
    repository.load_lifecycle_for_update.assert_awaited_once_with(
        project_id=lifecycle.resource.project_id,
        resource_id=lifecycle.resource.id,
    )
    repository.save_renewal.assert_awaited_once_with(renewed)


def test_lease_renewal_maps_revision_conflict_without_persisting() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    repository = AsyncMock()
    repository.load_lifecycle_for_update.return_value = lifecycle
    repository.current_time.return_value = now
    command = RenewDatabaseCommand(
        actor_id=uuid4(),
        project_id=lifecycle.resource.project_id,
        resource_id=lifecycle.resource.id,
        expected_revision=ResourceRevision(2).value,
        expires_at=now + timedelta(hours=1),
    )

    with pytest.raises(PlatformRequestError, match="Resource changed"):
        asyncio.run(RenewDatabaseLeaseHandler(repository).execute(command))

    repository.save_renewal.assert_not_awaited()


def test_delete_handler_applies_domain_transition_before_durable_persistence() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    actor_id, operation_id = uuid4(), uuid4()
    repository = AsyncMock()
    repository.load_lifecycle_for_update.return_value = lifecycle
    repository.current_time.return_value = now
    repository.load_deletion_operation.return_value = None
    repository.save_deletion.return_value = AcceptedResourceRequest(
        lifecycle.resource.id, operation_id
    )
    command = DeleteDatabaseCommand(
        actor_id=actor_id,
        project_id=lifecycle.resource.project_id,
        resource_id=lifecycle.resource.id,
    )

    result = asyncio.run(DeleteTemporaryDatabaseHandler(repository).execute(command))

    assert result.resource_id == lifecycle.resource.id
    assert result.operation_id == operation_id
    deleting = repository.save_deletion.await_args.args[0]
    operation = repository.save_deletion.await_args.args[1]
    assert deleting.resource.desired_state.value == "deleted"
    assert deleting.resource.status.value == "deleting"
    assert deleting.resource.revision == lifecycle.resource.revision + 1
    assert operation.action == "delete"
    assert operation.resource_revision == deleting.resource.generation
    repository.save_deletion.assert_awaited_once_with(deleting, operation, reason="requested")
