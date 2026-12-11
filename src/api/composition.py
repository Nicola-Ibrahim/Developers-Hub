"""API process composition root for the modular monolith."""

import asyncio
from collections.abc import Sequence

from dishka import AnyOf, AsyncContainer, Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from api.core.providers import APIProvider, APISettingsProvider
from api.settings.config import APISettings, get_api_settings
from backend_settings import BackendSettings
from hub import application as hub_application
from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.list_project_members import ListProjectMembersReader
from hub.contracts import HubAccountDeactivation
from hub.infra.credentials_provider import ResourceCredentialProvider
from hub.infra.persistence.repositories.project_access import (
    SQLAlchemyProjectAccessRules,
    SQLAlchemyProjectMembershipRepository,
)
from hub.module import HubModule
from identity import application as identity_application
from identity.contracts import IdentityUserDirectory
from identity.module import IdentityModule
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.infra.authorization.provider import AuthorizationProvider
from shared.mediator import HandlerDiscovery


class IdentityHubIntegrationProvider(Provider):
    """Bind the project access contract shared by Identity and Hub."""

    def __init__(self) -> None:
        super().__init__(scope=Scope.ACTION)

    @provide
    def project_access_rules(
        self,
        session: AsyncSession,
        identity_users: IdentityUserDirectory,
    ) -> AnyOf[SQLAlchemyProjectAccessRules, HubAccountDeactivation]:
        return SQLAlchemyProjectAccessRules(session, identity_users)

    @provide
    def project_access_repository(
        self,
        session: AsyncSession,
        rules: SQLAlchemyProjectAccessRules,
        identity_users: IdentityUserDirectory,
    ) -> SQLAlchemyProjectMembershipRepository:
        return SQLAlchemyProjectMembershipRepository(
            session=session,
            rules=rules,
            identity_users=identity_users,
        )

    @provide(provides=ProjectMembershipRepository)
    def membership_repository(
        self, repository: SQLAlchemyProjectMembershipRepository
    ) -> ProjectMembershipRepository:
        return repository

    @provide(provides=ListProjectMembersReader)
    def project_members_reader(
        self, repository: SQLAlchemyProjectMembershipRepository
    ) -> ListProjectMembersReader:
        return repository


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
