"""API and test composition root for the modular backend."""

import asyncio
from collections.abc import Sequence

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.fastapi import FastapiProvider
from sqlalchemy.ext.asyncio import AsyncEngine

from api.core.providers import APIProvider, APISettingsProvider
from api.settings.config import APISettings, get_api_settings
from backend_composition import IdentityPlatformIntegrationProvider
from backend_settings import BackendSettings
from hub.authorization import ALL_SCOPES
from hub.infra.credentials_provider import ResourceCredentialProvider
from hub.infra.providers import PlatformProvider
from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.infra.providers import IdentityProvider
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.infra.authorization.provider import AuthorizationProvider


def make_api_container(
    backend_settings: BackendSettings,
    database_settings: DatabaseSettings,
    *,
    api_settings: APISettings | None = None,
    engine: AsyncEngine | None = None,
    overrides: Sequence[Provider] = (),
) -> AsyncContainer:
    """Compose the API process graph without loading worker dependencies."""
    context: dict[type[object], object] = {
        BackendSettings: backend_settings,
        DatabaseSettings: database_settings,
        ExternalDatabase: ExternalDatabase(engine),
        PersonalTokenPolicy: PersonalTokenPolicy(tuple(ALL_SCOPES)),
        APISettings: api_settings or get_api_settings(),
    }
    return make_async_container(
        RuntimeContext(),
        DatabaseProvider(),
        AuthorizationProvider(),
        ResourceCredentialProvider(),
        PlatformProvider(),
        IdentityProvider(),
        IdentityPlatformIntegrationProvider(),
        APISettingsProvider(),
        APIProvider(),
        FastapiProvider(),
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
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
            self.container = make_api_container(
                backend_settings or BackendSettings(),  # type: ignore[call-arg]
                database_settings or DatabaseSettings(),  # type: ignore[call-arg]
                api_settings=api_settings,
                engine=engine,
            )
            self._owns_container = True

    async def start(self) -> None:
        """Initialize lazy backend resources without connecting or applying migrations."""
        if self._owns_container:
            await self.container.get(AsyncEngine)

    async def close(self) -> None:
        if self._owns_container:
            await self.container.close()
