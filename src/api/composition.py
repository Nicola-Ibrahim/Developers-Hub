"""API process composition root for the modular monolith."""

import asyncio
from collections.abc import Sequence

from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider
from sqlalchemy.ext.asyncio import AsyncEngine

from api.core.providers import APIProvider, APISettingsProvider
from api.settings.config import APISettings, get_api_settings
from backend_settings import BackendSettings
from hub import application as hub_application
from hub.application.interfaces.organizations import OrganizationRepository
from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.account_deactivation import ProjectAccountDeactivation
from hub.contracts import HubAccountDeactivation
from hub.infra.credentials_provider import ResourceCredentialProvider
from hub.module import HubModule
from identity import application as identity_application
from identity.module import IdentityModule
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.infra.authorization.provider import AuthorizationProvider
from shared.mediator import HandlerDiscovery


class IdentityHubIntegrationProvider(Provider):
    """Bind Hub's membership contract for cross-context account deactivation."""

    def __init__(self) -> None:
        super().__init__(scope=Scope.ACTION)

    @provide(provides=HubAccountDeactivation)
    def account_deactivation(
        self,
        memberships: ProjectMembershipRepository,
        organizations: OrganizationRepository,
    ) -> HubAccountDeactivation:
        return ProjectAccountDeactivation(memberships, organizations)


def make_api_container(
    backend_settings: BackendSettings,
    database_settings: DatabaseSettings,
    *,
    api_settings: APISettings | None = None,
    engine: AsyncEngine | None = None,
    overrides: Sequence[Provider] = (),
) -> AsyncContainer:
    """Build API dependencies and discover each context's handlers once."""
    context: dict[type[object], object] = {
        BackendSettings: backend_settings,
        DatabaseSettings: database_settings,
        ExternalDatabase: ExternalDatabase(engine),
        APISettings: api_settings or get_api_settings(),
    }
    identity_registry = HandlerDiscovery.discover(identity_application)
    hub_registry = HandlerDiscovery.discover(hub_application)
    return make_async_container(
        RuntimeContext(),
        DatabaseProvider(),
        AuthorizationProvider(),
        ResourceCredentialProvider(),
        HubModule(hub_registry),
        IdentityModule(identity_registry),
        IdentityHubIntegrationProvider(),
        APISettingsProvider(),
        APIProvider(),
        FastapiProvider(),
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )
