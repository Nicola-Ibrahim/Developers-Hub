"""Cross-context database adapters composed by API and worker runtimes."""

from dishka import AnyOf, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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


class IdentityPlatformIntegrationProvider(Provider):
    """Bind the project access contract shared by Identity and Developer Platform."""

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


class IdentityApiTransactionProvider(Provider):
    """Build Identity authentication transactions at the API boundary."""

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
