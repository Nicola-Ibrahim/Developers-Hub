"""Minimal Taskiq process composition root."""

import asyncio
from collections.abc import Sequence

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.taskiq import TaskiqProvider
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from backend_settings import BackendSettings
from hub.infra.credentials_provider import ResourceCredentialProvider
from hub.infra.worker_provider import ResourceWorkerProvider
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.taskiq.provider import TaskiqRuntimeProvider


class WorkerBackendSettings(BackendSettings):
    """Worker configuration without the API-only token pepper secret."""

    token_pepper: SecretStr | None = None  # type: ignore[assignment]


def make_worker_container(
    backend_settings: BackendSettings | None = None,
    *,
    database_settings: DatabaseSettings | None = None,
    engine: AsyncEngine | None = None,
    overrides: Sequence[Provider] = (),
) -> AsyncContainer:
    """Build only database, resource provisioning, recovery, and outbox services."""
    settings = backend_settings or WorkerBackendSettings()  # type: ignore[call-arg]
    database_config = database_settings or DatabaseSettings()  # type: ignore[call-arg]
    context: dict[type[object], object] = {
        BackendSettings: settings,
        DatabaseSettings: database_config,
        ExternalDatabase: ExternalDatabase(engine),
    }
    return make_async_container(
        RuntimeContext(),
        DatabaseProvider(),
        ResourceCredentialProvider(),
        ResourceWorkerProvider(),
        TaskiqProvider(),
        TaskiqRuntimeProvider(),
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )


async def start_worker(container: AsyncContainer) -> None:
    """Initialize lazy worker resources without connecting or applying migrations."""
    await container.get(AsyncEngine)


async def close_worker(container: AsyncContainer) -> None:
    await container.close()
