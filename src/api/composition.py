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
from hub.authorization import ALL_SCOPES
from hub.infra.credentials_provider import ResourceCredentialProvider
from hub.infra.persistence.repositories.project_access import (
    SQLAlchemyProjectAccessRules,
    SQLAlchemyProjectMembershipRepository,
)
from hub.module import HubModule
from identity import application as identity_application
from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.infra.persistence.models.user import InternalUserRow
from identity.infra.persistence.repositories.sessions import identity_repositories_for_session
from identity.module import IdentityModule
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.infra.authorization.provider import AuthorizationProvider
from shared.mediator import HandlerDiscovery


class IdentityPlatformIntegrationProvider(Provider):
    """Bind the project access contract shared by Identity and Hub."""

    def __init__(self) -> None:
        super().__init__(scope=Scope.ACTION)

    @provide
    def project_access_rules(
        self,
        session: AsyncSession,
    ) -> AnyOf[SQLAlchemyProjectAccessRules, IdentityProjectAccess]:
        return SQLAlchemyProjectAccessRules(session)

    @provide(provides=ProjectMembershipRepository)
    def project_access_repository(
        self,
        session: AsyncSession,
        rules: SQLAlchemyProjectAccessRules,
    ) -> SQLAlchemyProjectMembershipRepository:
        _, activity = identity_repositories_for_session(session, rules)
        return SQLAlchemyProjectMembershipRepository(
            session=session,
            rules=rules,
            user_row=InternalUserRow,
            record_activity=activity.record_project_access_activity,
            validation_error=IdentityValidationError,
        )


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
        PersonalTokenPolicy: PersonalTokenPolicy(tuple(ALL_SCOPES)),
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
        IdentityPlatformIntegrationProvider(),
        APISettingsProvider(),
        APIProvider(),
        FastapiProvider(),
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )
