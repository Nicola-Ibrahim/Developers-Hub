"""Cross-context database adapters composed by API and worker runtimes."""

from dishka import AnyOf, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.infra.persistence.repositories.project_access import (
    SQLAlchemyProjectAccessRules,
    SQLAlchemyProjectMembershipRepository,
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

    @provide(scope=Scope.ACTION, provides=ProjectMembershipRepository)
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
