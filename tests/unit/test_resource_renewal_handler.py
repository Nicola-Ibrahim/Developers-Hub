import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.resource_management.delete_database.command import DeleteDatabaseCommand
from hub.application.resource_management.delete_database.handler import (
    DeleteDatabaseHandler,
)
from hub.application.resource_management.renew_lease.command import RenewDatabaseCommand
from hub.application.resource_management.renew_lease.handler import (
    RenewDatabaseLeaseHandler,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.resource_management.operation import AcceptedResourceRequest
from hub.domain.resource_management.resource import Resource
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.revision import ResourceRevision


def _lifecycle(now: datetime) -> Resource:
    return Resource.request(
        resource_id=uuid4(),
        project_id=uuid4(),
        environment_id=uuid4(),
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName("feature-db"),
        specification=ResourceSpec("postgres", "16", "local", "small", max_lifetime_seconds=7200),
        now=now,
        ttl_seconds=1800,
    )


def test_lease_renewal_orchestrates_domain_transition_and_persistence() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    repository = AsyncMock()
    repository.get_for_update.return_value = lifecycle
    repository.current_time.return_value = now + timedelta(minutes=5)
    repository.save_renewal.return_value = "saved-snapshot"
    command = RenewDatabaseCommand(
        project_id=lifecycle.project_id,
        resource_id=lifecycle.id,
        expected_revision=1,
        expires_at=now + timedelta(hours=1),
    )

    result = asyncio.run(RenewDatabaseLeaseHandler(repository).execute(command))

    assert result == "saved-snapshot"
    renewed = repository.save_renewal.await_args.args[0]
    assert renewed.revision == 2
    assert renewed.lease.expires_at == now + timedelta(hours=1)
    repository.get_for_update.assert_awaited_once_with(
        project_id=lifecycle.project_id,
        resource_id=lifecycle.id,
    )
    repository.save_renewal.assert_awaited_once_with(renewed)


def test_lease_renewal_maps_revision_conflict_without_persisting() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    repository = AsyncMock()
    repository.get_for_update.return_value = lifecycle
    repository.current_time.return_value = now
    command = RenewDatabaseCommand(
        project_id=lifecycle.project_id,
        resource_id=lifecycle.id,
        expected_revision=ResourceRevision(2).value,
        expires_at=now + timedelta(hours=1),
    )

    with pytest.raises(PlatformRequestError, match="Resource changed"):
        asyncio.run(RenewDatabaseLeaseHandler(repository).execute(command))

    repository.save_renewal.assert_not_awaited()


def test_delete_handler_applies_domain_transition_before_durable_persistence() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    operation_id = uuid4()
    repository = AsyncMock()
    repository.get_for_update.return_value = lifecycle
    repository.current_time.return_value = now
    repository.load_deletion_operation.return_value = None
    repository.save_deletion.return_value = AcceptedResourceRequest(lifecycle.id, operation_id)
    command = DeleteDatabaseCommand(
        project_id=lifecycle.project_id,
        resource_id=lifecycle.id,
    )

    result = asyncio.run(DeleteDatabaseHandler(repository).execute(command))

    assert result.resource_id == lifecycle.id
    assert result.operation_id == operation_id
    deleting = repository.save_deletion.await_args.args[0]
    operation = repository.save_deletion.await_args.args[1]
    assert deleting.desired_state.value == "deleted"
    assert deleting.status.value == "deleting"
    assert deleting.revision == lifecycle.revision + 1
    assert operation.action == "delete"
    assert operation.resource_generation == deleting.generation
    repository.save_deletion.assert_awaited_once_with(deleting, operation, reason="requested")
