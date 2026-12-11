"""Hub bounded-context Dishka module."""

from uuid import UUID

from dishka import AsyncContainer, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession

from backend_settings import BackendSettings
from hub.application.integrations.get_repository import GetRepositoryReader
from hub.application.integrations.list_provider_integrations import ListProviderIntegrationsReader
from hub.application.integrations.list_repositories import ListRepositoriesReader
from hub.application.integrations.list_repository_members import ListRepositoryMembersReader
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    ProviderCredentialCipher,
)
from hub.application.interfaces.projects import ProjectRepository
from hub.application.interfaces.resources import (
    ResourceRepository,
)
from hub.application.projects.get_project import GetProjectReader
from hub.application.projects.list_projects import ListProjectsReader
from hub.application.resources.catalog import ApprovedPostgresCatalog
from hub.application.resources.get_operation import OperationProgressReader
from hub.application.resources.reader import ResourceReader
from hub.contracts import HubFacade as HubFacadeContract
from hub.domain.resources.capacity import ProjectQuotaConfiguration
from hub.infra.facade import HubFacade
from hub.infra.github import GitHubProviderAdapter
from hub.infra.operation_progress import CurrentOperationProgressReader
from hub.infra.persistence.authorization_facts import (
    AuthorizationFactsReader,
    SQLAlchemyAuthorizationFactsReader,
)
from hub.infra.persistence.repositories.integrations import SQLAlchemyIntegrationRepository
from hub.infra.persistence.repositories.projects import SQLAlchemyProjectRepository
from hub.infra.persistence.repositories.resource import SQLAlchemyResourceRepository
from hub.infra.security.provider_credentials import FernetProviderCredentialCipher
from identity.contracts import IdentityFacade as IdentityFacadeContract
from identity.contracts import IdentityUserDirectory
from shared.authorization.credentials import RequestCredentials
from shared.infra.dispatch import register_handlers
from shared.mediator import HandlerRegistry


class HubModule(Provider):
    """Register Hub handlers, provider clients, and scoped repositories."""

    @provide(scope=Scope.REQUEST, provides=HubFacadeContract)
    def facade(
        self,
        container: AsyncContainer,
        identity: IdentityFacadeContract,
        credentials: RequestCredentials,
    ) -> HubFacade:
        return HubFacade(container, identity, credentials, self._registry)

    @provide(scope=Scope.ACTION, provides=AuthorizationFactsReader)
    def authorization_facts_reader(
        self, session: AsyncSession, identity_users: IdentityUserDirectory
    ) -> AuthorizationFactsReader:
        return SQLAlchemyAuthorizationFactsReader(session, identity_users)

    operation_progress_reader = provide(
        CurrentOperationProgressReader,
        provides=OperationProgressReader,
        scope=Scope.REQUEST,
    )

    def __init__(self, registry: HandlerRegistry) -> None:
        super().__init__(scope=Scope.ACTION)
        self._registry = registry
        register_handlers(self, registry)

    @provide(scope=Scope.APP)
    def installation_id(self, settings: BackendSettings) -> UUID | None:
        return settings.installation_id

    @provide(scope=Scope.APP)
    def project_quota_policy(self) -> ProjectQuotaConfiguration:
        return ProjectQuotaConfiguration()

    @provide(scope=Scope.APP)
    def provider_credential_cipher(
        self, settings: BackendSettings
    ) -> ProviderCredentialCipher | None:
        if settings.provider_credential_key is None or settings.provider_credential_key_id is None:
            return None
        return FernetProviderCredentialCipher(
            settings.provider_credential_key.get_secret_value(),
            settings.provider_credential_key_id,
        )

    @provide(scope=Scope.APP)
    def approved_catalog(self, settings: BackendSettings) -> ApprovedPostgresCatalog:
        from hub.application.resources.catalog import PostgresOption

        enabled = settings.local_provider_enabled and settings.resource_key is not None
        return ApprovedPostgresCatalog(
            (
                PostgresOption(
                    requestable=enabled,
                    unavailable_reason=None if enabled else "provider_not_enabled",
                ),
            )
        )

    @provide(scope=Scope.APP)
    def github_provider(self, settings: BackendSettings) -> GitHubProvider:
        return GitHubProviderAdapter(settings.github_api_url)

    integration_repository = provide(SQLAlchemyIntegrationRepository, scope=Scope.ACTION)

    @provide(scope=Scope.ACTION, provides=IntegrationRepository)
    def integration_write_repository(
        self, repository: SQLAlchemyIntegrationRepository
    ) -> IntegrationRepository:
        return repository

    @provide(scope=Scope.ACTION, provides=GetRepositoryReader)
    def get_repository_reader(
        self, repository: SQLAlchemyIntegrationRepository
    ) -> GetRepositoryReader:
        return repository

    @provide(scope=Scope.ACTION, provides=ListProviderIntegrationsReader)
    def provider_integrations_reader(
        self, repository: SQLAlchemyIntegrationRepository
    ) -> ListProviderIntegrationsReader:
        return repository

    @provide(scope=Scope.ACTION, provides=ListRepositoriesReader)
    def repositories_reader(
        self, repository: SQLAlchemyIntegrationRepository
    ) -> ListRepositoriesReader:
        return repository

    @provide(scope=Scope.ACTION, provides=ListRepositoryMembersReader)
    def repository_members_reader(
        self, repository: SQLAlchemyIntegrationRepository
    ) -> ListRepositoryMembersReader:
        return repository

    project_repository = provide(SQLAlchemyProjectRepository, scope=Scope.ACTION)

    @provide(scope=Scope.ACTION, provides=ProjectRepository)
    def project_write_repository(
        self, repository: SQLAlchemyProjectRepository
    ) -> ProjectRepository:
        return repository

    @provide(scope=Scope.ACTION, provides=GetProjectReader)
    def get_project_reader(self, repository: SQLAlchemyProjectRepository) -> GetProjectReader:
        return repository

    @provide(scope=Scope.ACTION, provides=ListProjectsReader)
    def list_projects_reader(self, repository: SQLAlchemyProjectRepository) -> ListProjectsReader:
        return repository

    resource_repository = provide(SQLAlchemyResourceRepository, scope=Scope.ACTION)

    @provide(scope=Scope.ACTION, provides=ResourceRepository)
    def resource_write_repository(
        self, repository: SQLAlchemyResourceRepository
    ) -> ResourceRepository:
        return repository

    @provide(scope=Scope.ACTION, provides=ResourceReader)
    def resource_reader(self, repository: SQLAlchemyResourceRepository) -> ResourceReader:
        return repository
