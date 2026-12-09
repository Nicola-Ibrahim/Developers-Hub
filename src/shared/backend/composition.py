"""Explicit API and worker dependency composition roots."""

import asyncio
from collections.abc import Mapping, Sequence

from dishka import AsyncContainer, Provider, make_async_container

from backend_settings import BackendSettings
from hub.infra.credentials_provider import ResourceCredentialProvider
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.infra.authorization.provider import AuthorizationProvider


def make_api_container(
    backend_settings: BackendSettings,
    database_settings: DatabaseSettings,
    database: ExternalDatabase,
    *,
    host_providers: Sequence[Provider] = (),
    overrides: Sequence[Provider] = (),
    extra_context: Mapping[type[object], object] | None = None,
) -> AsyncContainer:
    """Compose the API graph, including both bounded contexts and authorization."""
    from backend_composition import IdentityPlatformIntegrationProvider
    from hub.authorization import ALL_SCOPES
    from hub.infra.providers import PlatformProvider
    from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
    from identity.infra.providers import IdentityProvider

    context: dict[type[object], object] = {
        BackendSettings: backend_settings,
        DatabaseSettings: database_settings,
        ExternalDatabase: database,
        PersonalTokenPolicy: PersonalTokenPolicy(tuple(ALL_SCOPES)),
    }
    if extra_context:
        context.update(extra_context)

    common_providers: tuple[Provider, ...] = (
        RuntimeContext(),
        DatabaseProvider(),
        AuthorizationProvider(),
        ResourceCredentialProvider(),
        PlatformProvider(),
        IdentityProvider(),
    )
    identity_providers: tuple[Provider, ...] = (IdentityPlatformIntegrationProvider(),)

    return make_async_container(
        *common_providers,
        *identity_providers,
        *host_providers,
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )


def make_worker_container(
    backend_settings: BackendSettings,
    database_settings: DatabaseSettings,
    database: ExternalDatabase,
    *,
    host_providers: Sequence[Provider] = (),
    overrides: Sequence[Provider] = (),
) -> AsyncContainer:
    """Compose only database, resource credential, and worker dependencies."""
    context: dict[type[object], object] = {
        BackendSettings: backend_settings,
        DatabaseSettings: database_settings,
        ExternalDatabase: database,
    }
    worker_providers: tuple[Provider, ...] = (
        RuntimeContext(),
        DatabaseProvider(),
        ResourceCredentialProvider(),
    )
    return make_async_container(
        *worker_providers,
        *host_providers,
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )
