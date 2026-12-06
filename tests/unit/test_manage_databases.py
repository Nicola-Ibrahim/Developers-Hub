"""Lifecycle application actions keep authorization and secrets out of ordinary views."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.application.interfaces.resources import (
    DatabaseCredentials,
    ResourceConnectionSecret,
)
from hub.application.resource_management.read_connection.handler import (
    GetDatabaseConnectionQueryHandler,
)
from hub.application.resource_management.read_connection.query import (
    GetDatabaseConnectionQuery,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.resource_management.lease import ResourceLease
from hub.domain.resource_management.resource import Resource
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.resource_name import ResourceName
from hub.domain.resource_management.resource_spec import ResourceSpec
from hub.domain.resource_management.statuses import DesiredState, ResourceStatus


def test_connection_handler_requires_cipher_before_sensitive_read():
    class Repository:
        async def connection(self, **_kwargs):
            raise AssertionError("Unauthorized connection read reached persistence")

    project_id, user_id, resource_id = uuid4(), uuid4(), uuid4()

    with pytest.raises(PlatformRequestError) as error:
        asyncio.run(
            GetDatabaseConnectionQueryHandler(Repository(), None).execute(
                GetDatabaseConnectionQuery(
                    actor_id=user_id, project_id=project_id, resource_id=resource_id
                )
            )
        )
    assert error.value.code == "credentials_unavailable"


def test_connection_encodes_credential_components_without_exposing_repr():
    resource_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    lifecycle = ResourceLifecycle(
        Resource(
            id=resource_id,
            project_id=project_id,
            environment_id=uuid4(),
            owner_id=user_id,
            installation_id=uuid4(),
            name=ResourceName("feature-db"),
            specification=ResourceSpec("postgres", "16", "local", "small"),
            lease=ResourceLease(now - timedelta(minutes=5), now + timedelta(hours=1), 7200),
            desired_state=DesiredState.RUNNING,
            status=ResourceStatus.READY,
            revision=1,
            generation=1,
            created_at=now - timedelta(minutes=5),
        )
    )

    class Repository:
        async def load_lifecycle_for_update(self, **kwargs):
            assert kwargs == {
                "project_id": project_id,
                "resource_id": resource_id,
                "shared_lock": True,
            }
            return lifecycle

        async def current_time(self):
            return now

        async def connection(self, **kwargs):
            assert kwargs["resource_id"] == resource_id
            assert kwargs["project_id"] == project_id
            assert kwargs["now"] == now
            return ResourceConnectionSecret(resource_id, "::1", 5432, b"encrypted", "key-1")

    class Cipher:
        def decrypt(self, actual_id, ciphertext, key_id):
            assert (actual_id, ciphertext, key_id) == (resource_id, b"encrypted", "key-1")
            return DatabaseCredentials(
                user="user@name",
                database="db/name",
                password="pass:word",
                administrator_password="private-admin",
            )

    result = asyncio.run(
        GetDatabaseConnectionQueryHandler(Repository(), Cipher()).execute(
            GetDatabaseConnectionQuery(
                actor_id=user_id, project_id=project_id, resource_id=resource_id
            )
        )
    )
    assert result.connection_string == ("postgresql://user%40name:pass%3Aword@[::1]:5432/db%2Fname")
    assert "pass:word" not in repr(result)
