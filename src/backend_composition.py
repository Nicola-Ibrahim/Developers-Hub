"""Cross-context database adapters composed by API and worker runtimes."""

from dishka import AnyOf, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.infra.persistence.repositories.project_access import (
    SQLAlchemyProjectAccessRules,
    SQLAlchemyProjectMembershipRepository,
)
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.infra.persistence.models.user import InternalUserRow
from identity.infra.persistence.repositories.sessions import identity_repositories_for_session


class IdentityPlatformIntegrationProvider(Provider):
    """Bind the project access contract shared by Identity and Developer Platform."""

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
