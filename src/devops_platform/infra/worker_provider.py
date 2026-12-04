"""Bind Developer Platform worker hosts at the process boundary."""

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from backend_settings import BackendSettings
from devops_platform.application.interfaces.resources import (
    LocalDatabaseProvider,
    ProvisioningQueue,
    ResourceCredentialCipher,
)
from devops_platform.application.interfaces.software_delivery import ResourceProvisioner
from devops_platform.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from devops_platform.application.workers.resource_operations.handler import ResourceWorkerHandler
from devops_platform.infra.github import GitHubRepositoryAdapter
from devops_platform.infra.persistence.repositories.worker_queue import (
    PostgresResourceEffectGuard,
    SqlAlchemyProvisioningQueue,
)
from devops_platform.infra.provisioning.adapters.docker_application import DockerApplicationAdapter
from devops_platform.infra.provisioning.adapters.docker_postgres import DockerPostgresProvider
from devops_platform.infra.provisioning.workers.application_host import ApplicationDeliveryHost
from devops_platform.infra.provisioning.workers.application_resources import (
    LedgerApplicationResources,
)
from devops_platform.infra.security.approval import StaticApprovedImageCatalog
from devops_platform.infra.security.fingerprint import ResourceLedgerRequestFingerprint
from devops_platform.infra.templates.catalog import FilesystemTemplateCatalog
from shared.authorization.interfaces import AuthorizationDecisionPort


class ApplicationWorkerProvider(Provider):
    @provide(scope=Scope.APP)
    def application_resources(
        self,
        sessions: async_sessionmaker[AsyncSession],
        catalog: ApprovedPostgresCatalog,
        fingerprint: ResourceLedgerRequestFingerprint,
        settings: BackendSettings,
        authorizer: AuthorizationDecisionPort,
    ) -> ResourceProvisioner:
        return LedgerApplicationResources(
            sessions, catalog, fingerprint, settings.installation_id, authorizer
        )

    @provide(scope=Scope.APP)
    def resource_request_fingerprint(self) -> ResourceLedgerRequestFingerprint:
        return ResourceLedgerRequestFingerprint()

    @provide(scope=Scope.APP)
    def provisioning_queue(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: BackendSettings,
        cipher: ResourceCredentialCipher | None,
    ) -> ProvisioningQueue:
        if (
            not settings.local_provider_enabled
            or settings.installation_id is None
            or cipher is None
        ):
            raise RuntimeError("Local resource provisioning is not configured")
        return SqlAlchemyProvisioningQueue(
            sessions, settings.installation_id, cipher, settings.resource_key_id
        )

    @provide(scope=Scope.APP)
    def local_database_provider(self, settings: BackendSettings) -> LocalDatabaseProvider:
        if (
            not settings.local_provider_enabled
            or settings.installation_id is None
            or settings.resource_key is None
        ):
            raise RuntimeError("Local resource provisioning is not configured")
        return DockerPostgresProvider(
            settings.docker_url,
            settings.postgres_image,
            settings.advertised_host,
        )

    @provide(scope=Scope.REQUEST)
    def resource_worker_handler(
        self,
        queue: ProvisioningQueue,
        provider: LocalDatabaseProvider,
        engine: AsyncEngine,
    ) -> ResourceWorkerHandler:
        return ResourceWorkerHandler(queue, provider, PostgresResourceEffectGuard(engine))

    @provide(scope=Scope.REQUEST)
    def delivery_host(
        self,
        engine: AsyncEngine,
        sessions: async_sessionmaker[AsyncSession],
        templates: FilesystemTemplateCatalog,
        images: StaticApprovedImageCatalog,
        repository_provisioner: GitHubRepositoryAdapter | None,
        resources: ResourceProvisioner,
        deployer: DockerApplicationAdapter | None,
    ) -> ApplicationDeliveryHost:
        return ApplicationDeliveryHost(
            sessions=sessions,
            templates=templates,
            images=images,
            repositories=repository_provisioner,
            resources=resources,
            deployer=deployer,
            effect_guard=PostgresResourceEffectGuard(engine),
        )
