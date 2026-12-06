"""Worker-only backend runtime without importing FastAPI composition."""

from dishka import AsyncContainer, Provider
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from backend_settings import BackendSettings
from devops_platform.infra.worker_provider import ApplicationWorkerProvider
from shared.backend.composition import make_backend_container
from shared.db.providers import ExternalDatabase
from shared.db.settings import DatabaseSettings


class WorkerBackendSettings(BackendSettings):
    """Worker configuration without the API-only token pepper secret."""

    token_pepper: SecretStr | None = None  # type: ignore[assignment]


class WorkerBackendRuntime:
    """Own a Taskiq worker's shared backend container and database lifecycle."""

    def __init__(
        self,
        backend_settings: BackendSettings | None = None,
        *,
        database_settings: DatabaseSettings | None = None,
        engine: AsyncEngine | None = None,
        container: AsyncContainer | None = None,
        overrides: tuple[Provider, ...] = (),
    ) -> None:
        if container is None:
            from dishka.integrations.taskiq import TaskiqProvider

            from shared.taskiq.provider import TaskiqRuntimeProvider

            settings = backend_settings or WorkerBackendSettings()  # type: ignore[call-arg]
            database_config = database_settings or DatabaseSettings()  # type: ignore[call-arg]
            self.container = make_backend_container(
                settings,
                database_config,
                ExternalDatabase(engine),
                host_providers=(
                    ApplicationWorkerProvider(),
                    TaskiqProvider(),
                    TaskiqRuntimeProvider(),
                ),
                overrides=overrides,
                include_identity=False,
            )
            self._owns_container = True
        else:
            self.container = container
            self._owns_container = False

    async def start(self) -> None:
        """Initialize lazy worker resources without connecting or applying migrations."""
        if self._owns_container:
            await self.container.get(AsyncEngine)

    async def close(self) -> None:
        if self._owns_container:
            await self.container.close()
