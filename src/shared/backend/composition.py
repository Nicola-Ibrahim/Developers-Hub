"""Shared container construction for isolated process composition roots."""

import asyncio
from collections.abc import Sequence

from dishka import AsyncContainer, Provider, make_async_container

from backend_settings import BackendSettings
from hub.infra.credentials_provider import ResourceCredentialProvider
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings


def make_worker_container(
    backend_settings: BackendSettings,
    database_settings: DatabaseSettings,
    database: ExternalDatabase,
    *,
    host_providers: Sequence[Provider] = (),
    overrides: Sequence[Provider] = (),
) -> AsyncContainer:
    """Compose shared database services with worker-owned providers."""
    context: dict[type[object], object] = {
        BackendSettings: backend_settings,
        DatabaseSettings: database_settings,
        ExternalDatabase: database,
    }
    providers: tuple[Provider, ...] = (
        RuntimeContext(),
        DatabaseProvider(),
        ResourceCredentialProvider(),
    )
    return make_async_container(
        *providers,
        *host_providers,
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )
