"""Process-neutral context and cross-context provider registrations."""

from dishka import AnyOf, Provider, Scope, from_context, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend_settings import BackendSettings
from devops_platform.application.interfaces.project_access import ProjectAccessRepository
from devops_platform.infra.persistence.repositories.project_access import (
    SQLAlchemyProjectAccessRepository,
    SQLAlchemyProjectAccessRules,
)
from identity.application.interfaces.identity_transactions import IdentityTransaction
from identity.application.interfaces.token_operations import ApiTokenTransaction
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.infra.persistence.api_token_transactions import SqlAlchemyApiTokenTransaction
from identity.infra.persistence.identity_transactions import SqlAlchemyIdentityTransaction
from identity.infra.persistence.models.user import InternalUserRow
from identity.infra.persistence.repositories.api_tokens import SQLAlchemyApiTokenRepository
from identity.infra.persistence.repositories.sessions import identity_repositories_for_session
from identity.infra.providers import IdentityTokenScopePolicy
from shared.authorization.credentials import RequestCredentials
from shared.db.providers import ExternalDatabase
from shared.db.settings import DatabaseSettings


class RuntimeContext(Provider):
    backend_settings = from_context(BackendSettings, scope=Scope.APP)
    database_settings = from_context(DatabaseSettings, scope=Scope.APP)
    database = from_context(ExternalDatabase, scope=Scope.APP)
    identity_token_scopes = from_context(IdentityTokenScopePolicy, scope=Scope.APP)

    @provide(scope=Scope.REQUEST)
    def request_credentials(self) -> RequestCredentials:
        return RequestCredentials()


class IdentityApiTransactionProvider(Provider):
    """Compose API transaction adapters for Identity authentication workflows."""

    @provide(scope=Scope.REQUEST)
    def browser_transaction(
        self, sessions: async_sessionmaker[AsyncSession]
    ) -> IdentityTransaction:
        return SqlAlchemyIdentityTransaction(
            sessions,
            lambda session: identity_repositories_for_session(
                session, SQLAlchemyProjectAccessRules(session)
            ),
        )

    @provide(scope=Scope.REQUEST)
    def api_token_transaction(
        self, sessions: async_sessionmaker[AsyncSession]
    ) -> ApiTokenTransaction:
        return SqlAlchemyApiTokenTransaction(
            sessions,
            lambda session: SQLAlchemyApiTokenRepository(
                session, SQLAlchemyProjectAccessRules(session)
            ),
        )

class IdentityPlatformIntegrationProvider(Provider):
    """Compose shared Identity/Platform project-access persistence adapters."""

    @provide(scope=Scope.ACTION)
    def project_access_rules(
        self,
        session: AsyncSession,
    ) -> AnyOf[SQLAlchemyProjectAccessRules, IdentityProjectAccess]:
        return SQLAlchemyProjectAccessRules(session)

    @provide(scope=Scope.ACTION, provides=ProjectAccessRepository)
    def project_access_repository(
        self,
        session: AsyncSession,
        rules: SQLAlchemyProjectAccessRules,
    ) -> SQLAlchemyProjectAccessRepository:
        _, activity = identity_repositories_for_session(session, rules)
        return SQLAlchemyProjectAccessRepository(
            session=session,
            rules=rules,
            user_row=InternalUserRow,
            record_activity=activity.record_project_access_activity,
            validation_error=IdentityValidationError,
        )
