import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.interfaces.resources import AcceptedResourceRequest, ResourceProjection
from hub.application.resources.delete_database import (
    DeleteDatabaseCommand,
    DeleteDatabaseHandler,
)
from hub.application.resources.renew_lease import (
    RenewDatabaseLeaseCommand,
    RenewDatabaseLeaseHandler,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.resources.resource import Resource, ResourceName, ResourceRevision
from hub.domain.resources.specification import ResourceSpecification


def _lifecycle(now: datetime) -> Resource:
    return Resource.request(
        resource_id=uuid4(),
        project_id=uuid4(),
        environment_id=uuid4(),
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName("feature-db"),
        specification=ResourceSpecification("postgres", "16", "local", "small"),
        now=now,
        ttl_seconds=1800,
        max_lifetime_seconds=7200,
    )


def test_lease_renewal_orchestrates_domain_transition_and_persistence() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    repository = AsyncMock()
    repository.get_for_update.return_value = lifecycle
    repository.current_time.return_value = now + timedelta(minutes=5)
    repository.save_renewal.side_effect = lambda resource: ResourceProjection(
        id=resource.id,
        project_id=resource.project_id,
        environment_id=resource.environment_id,
        owner_id=resource.owner_id,
        display_name=resource.name.value,
        template_id=resource.specification.template_id,
        target_id=resource.specification.target_id,
        size_id=resource.specification.size_id,
        desired_state=resource.desired_state.value,
        status=resource.status.value,
        revision=resource.revision,
        created_at=resource.created_at,
        expires_at=resource.lease.expires_at,
        failure_code=resource.failure_code,
    )
    command = RenewDatabaseLeaseCommand(
        resource_id=lifecycle.id,
        expected_revision=1,
        expires_at=now + timedelta(hours=1),
    )

    result = asyncio.run(RenewDatabaseLeaseHandler(repository).execute(command))

    assert result.id == lifecycle.id
    assert result.revision == 2
    assert result.expires_at == now + timedelta(hours=1)
    renewed = repository.save_renewal.await_args.args[0]
    assert renewed.revision == 2
    assert renewed.lease.expires_at == now + timedelta(hours=1)
    repository.get_for_update.assert_awaited_once_with(
        resource_id=lifecycle.id,
    )
    repository.save_renewal.assert_awaited_once_with(renewed)


def test_lease_renewal_maps_revision_conflict_without_persisting() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _lifecycle(now)
    repository = AsyncMock()
    repository.get_for_update.return_value = lifecycle
    repository.current_time.return_value = now
    command = RenewDatabaseLeaseCommand(
        resource_id=lifecycle.id,
        expected_revision=ResourceRevision(2).value,
        expires_at=now + timedelta(hours=1),
    )

    with pytest.raises(HubApplicationError, match="Resource changed"):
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
