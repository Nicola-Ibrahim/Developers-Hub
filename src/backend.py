"""API and test composition root for the modular backend."""

from dishka import AsyncContainer, Provider
from dishka.integrations.fastapi import FastapiProvider
from sqlalchemy.ext.asyncio import AsyncEngine

from api.core.providers import APIProvider, APISettingsProvider
from api.settings.config import APISettings, get_api_settings
from backend_settings import BackendSettings
from shared.backend.composition import make_backend_container
from shared.db.providers import ExternalDatabase
from shared.db.settings import DatabaseSettings


class BackendContainer:
    """Build API or combined containers from supplied dependencies.

    Process-neutral providers live in ``shared.backend``. This class only adds
    process-specific providers, so the HTTP process does not import Taskiq and
    the Taskiq worker can use ``WorkerBackendRuntime`` without importing this API
    composition root.
    """

    def __init__(
        self,
        backend_settings: BackendSettings,
        database_settings: DatabaseSettings,
        *,
        api_settings: APISettings | None = None,
        engine: AsyncEngine | None = None,
        overrides: tuple[Provider, ...] = (),
    ) -> None:
        self._backend_settings = backend_settings
        self._database_settings = database_settings
        self._api_settings = api_settings
        self._database = ExternalDatabase(engine)
        self._overrides = overrides

    def api(self) -> AsyncContainer:
        api_settings = self._api_settings or get_api_settings()
        return self._compose(
            APISettingsProvider(),
            APIProvider(),
            FastapiProvider(),
            api_settings=api_settings,
        )

    def combined(self) -> AsyncContainer:
        from devops_platform.infra.worker_provider import ApplicationWorkerProvider

        api_settings = self._api_settings or get_api_settings()
        return self._compose(
            APISettingsProvider(),
            APIProvider(),
            FastapiProvider(),
            ApplicationWorkerProvider(),
            api_settings=api_settings,
        )

    def _compose(
        self, *host_providers: Provider, api_settings: APISettings | None = None
    ) -> AsyncContainer:
        context: dict[type[object], object] = {}
        if api_settings is not None:
            context[APISettings] = api_settings
        return make_backend_container(
            self._backend_settings,
            self._database_settings,
            self._database,
            host_providers=host_providers,
            overrides=self._overrides,
            extra_context=context,
        )


class BackendRuntime:
    """Own API runtime startup and shutdown for the app factory."""

    def __init__(
        self,
        backend_settings: BackendSettings | None = None,
        *,
        database_settings: DatabaseSettings | None = None,
        api_settings: APISettings | None = None,
        engine: AsyncEngine | None = None,
        container: AsyncContainer | None = None,
    ) -> None:
        if container is not None:
            self.container = container
            self._owns_container = False
        else:
            containers = BackendContainer(
                backend_settings or BackendSettings(),  # type: ignore[call-arg]
                database_settings or DatabaseSettings(),  # type: ignore[call-arg]
                api_settings=api_settings,
                engine=engine,
            )
            self.container = containers.api()
            self._owns_container = True

    async def start(self) -> None:
        """Initialize lazy backend resources without connecting or applying migrations."""
        if self._owns_container:
            await self.container.get(AsyncEngine)

    async def close(self) -> None:
        if self._owns_container:
            await self.container.close()
