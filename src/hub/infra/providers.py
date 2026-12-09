"""Dependency registrations owned by the Hub Platform bounded context."""

from uuid import UUID

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from backend_settings import BackendSettings
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from hub.application.interfaces.module import PlatformModule as PlatformModuleContract
from hub.application.interfaces.operation_progress import OperationProgressReader
from hub.application.interfaces.projects import ProjectRepository
from hub.application.interfaces.provider_credentials import ProviderCredentialCipher
from hub.application.interfaces.resources import (
    RequestFingerprint,
    ResourceRepository,
)
from hub.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from hub.domain.projects.project_directory import ProjectDirectory
from hub.domain.resource_management.project_quota_policy import ProjectQuotaPolicy
from hub.infra.github import GitHubProviderAdapter
from hub.infra.handlers import PLATFORM_HANDLER_REGISTRY
from hub.infra.module import PlatformModule
from hub.infra.operation_progress import CurrentOperationProgressReader
from hub.infra.persistence.repositories.integrations import SQLAlchemyIntegrationRepository
from hub.infra.persistence.repositories.project_access_directory import SQLAlchemyProjectDirectory
from hub.infra.persistence.repositories.projects import SQLAlchemyProjectRepository
from hub.infra.persistence.repositories.resource import SQLAlchemyResourceRepository
from hub.infra.security.fingerprint import Sha256RequestFingerprint
from hub.infra.security.provider_credentials import FernetProviderCredentialCipher
from shared.db.settings import DatabaseSettings
from shared.infra.dispatch import register_handlers


class PlatformProvider(Provider):
    """Register API handlers, provider clients, and scoped repositories."""

    platform = provide(PlatformModule, provides=PlatformModuleContract, scope=Scope.REQUEST)

    @provide(scope=Scope.REQUEST)
    def operation_progress_reader(
        self,
        module: PlatformModuleContract,
        engine: AsyncEngine,
        settings: DatabaseSettings,
    ) -> OperationProgressReader:
        return CurrentOperationProgressReader(module, engine, settings)

    def __init__(self) -> None:
        super().__init__()
        register_handlers(self, PLATFORM_HANDLER_REGISTRY, scope=Scope.ACTION)

    @provide(scope=Scope.APP)
    def installation_id(self, settings: BackendSettings) -> UUID | None:
        return settings.installation_id

    @provide(scope=Scope.APP)
    def project_quota_policy(self) -> ProjectQuotaPolicy:
        return ProjectQuotaPolicy()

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
        from hub.application.resource_management.catalog.models import PostgresOption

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

    @provide(scope=Scope.ACTION)
    def integration_repository(
        self, session: AsyncSession, cipher: ProviderCredentialCipher | None
    ) -> IntegrationRepository:
        return SQLAlchemyIntegrationRepository(session, cipher)

    project_directory = provide(
        SQLAlchemyProjectDirectory, provides=ProjectDirectory, scope=Scope.ACTION
    )
    project_repository = provide(
        SQLAlchemyProjectRepository,
        provides=ProjectRepository,
        scope=Scope.ACTION,
    )
    resource_repository = provide(
        SQLAlchemyResourceRepository,
        provides=ResourceRepository,
        scope=Scope.ACTION,
    )
    request_fingerprint = provide(
        Sha256RequestFingerprint, provides=RequestFingerprint, scope=Scope.APP
    )
