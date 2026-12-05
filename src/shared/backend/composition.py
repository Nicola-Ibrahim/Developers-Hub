"""Common provider graph shared by the API and background worker processes."""

import asyncio
from collections.abc import Mapping, Sequence

from dishka import AsyncContainer, Provider, make_async_container

from backend_composition import IdentityApiTransactionProvider, IdentityPlatformIntegrationProvider
from backend_settings import BackendSettings
from devops_platform.authorization import ALL_SCOPES
from devops_platform.infra.providers import DeveloperPlatformProvider
from identity.infra.providers import IdentityProvider, IdentityTokenScopePolicy
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.infra.authorization.provider import AuthorizationProvider


def make_backend_container(
    backend_settings: BackendSettings,
    database_settings: DatabaseSettings,
    database: ExternalDatabase,
    *,
    host_providers: Sequence[Provider] = (),
    overrides: Sequence[Provider] = (),
    extra_context: Mapping[type[object], object] | None = None,
    include_identity: bool = True,
) -> AsyncContainer:
    """Build the shared bounded-context providers with process-specific additions.

    API and worker processes share database, authorization, Identity, and Developer
    Platform providers. Their host providers and context values are supplied by the
    process composition root, avoiding duplicate common registrations.
    """
    context: dict[type[object], object] = {
        BackendSettings: backend_settings,
        DatabaseSettings: database_settings,
        ExternalDatabase: database,
        IdentityTokenScopePolicy: IdentityTokenScopePolicy(tuple(ALL_SCOPES)),
    }
    if extra_context:
        context.update(extra_context)

    common_providers: tuple[Provider, ...] = (
        RuntimeContext(),
        DatabaseProvider(),
        AuthorizationProvider(),
        DeveloperPlatformProvider(),
    )
    identity_providers: tuple[Provider, ...] = (IdentityPlatformIntegrationProvider(),)
    identity_handler_providers: tuple[Provider, ...] = (
        (IdentityApiTransactionProvider(), IdentityProvider()) if include_identity else ()
    )

    return make_async_container(
        *common_providers,
        *identity_providers,
        *identity_handler_providers,
        *host_providers,
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )
