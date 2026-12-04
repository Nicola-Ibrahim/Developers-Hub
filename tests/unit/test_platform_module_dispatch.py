"""The platform contract has one explicit and resolvable binding per message."""

import asyncio

from dishka import Scope
from sqlalchemy.ext.asyncio import AsyncSession

from backend import BackendContainer
from backend_settings import BackendSettings
from devops_platform.application.interfaces.resources import ResourceRepository
from devops_platform.application.resource_management.list_resources.handler import (
    ReadResourcesHandler,
)
from devops_platform.application.resource_management.read_activity.handler import (
    ListResourceActivityQueryHandler,
)
from devops_platform.application.resource_management.read_connection.handler import (
    GetDatabaseConnectionQueryHandler,
)
from devops_platform.application.resource_management.renew_lease.handler import (
    RenewDatabaseLeaseHandler,
)
from devops_platform.application.resource_management.submit_database_request.handler import (
    RequestTemporaryDatabaseHandler,
)
from devops_platform.infra.handlers import PLATFORM_HANDLER_REGISTRY
from shared.db.settings import DatabaseSettings


def test_every_platform_message_is_registered_once() -> None:
    registered = set(PLATFORM_HANDLER_REGISTRY.commands) | set(PLATFORM_HANDLER_REGISTRY.queries)
    assert len(registered) == len(PLATFORM_HANDLER_REGISTRY.commands) + len(
        PLATFORM_HANDLER_REGISTRY.queries
    )
    assert all(message.__module__ != "devops_platform.application.module" for message in registered)


def test_every_platform_handler_resolves_in_operation_scope_without_database_io() -> None:
    backend_settings = BackendSettings(token_pepper="t" * 40)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost:1/devops_hub_test"
    )

    async def verify() -> None:
        container = BackendContainer(backend_settings, database_settings).combined()
        try:
            async with container() as request_scope, request_scope(scope=Scope.ACTION) as scope:
                component = "platform_action"
                repository = await scope.get(ResourceRepository, component=component)
                for handler in (
                    RequestTemporaryDatabaseHandler,
                    RenewDatabaseLeaseHandler,
                    GetDatabaseConnectionQueryHandler,
                    ListResourceActivityQueryHandler,
                    ReadResourcesHandler,
                ):
                    assert (await scope.get(handler, component=component)).repository is repository
                handlers = (
                    *PLATFORM_HANDLER_REGISTRY.commands.values(),
                    *PLATFORM_HANDLER_REGISTRY.queries.values(),
                )
                for handler in handlers:
                    assert isinstance(await scope.get(handler, component=component), handler)
                await (await scope.get(AsyncSession, component=component)).close()
        finally:
            await container.close()

    asyncio.run(verify())
