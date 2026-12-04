"""Dishka registrations owned by the Developer Platform bounded context."""

from importlib.resources import files
from pathlib import Path

from dishka import AnyOf, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from backend_settings import BackendSettings
from devops_platform.application.interfaces.applications import (
    ApplicationCreationRepository,
    ApplicationReadRepository,
)
from devops_platform.application.interfaces.module import DeveloperPlatformModule as PlatformModule
from devops_platform.application.interfaces.operation_progress import OperationProgressReader
from devops_platform.application.interfaces.projects import ProjectRegistrationRepository
from devops_platform.application.interfaces.resources import (
    ResourceCredentialCipher,
    ResourceRepository,
)
from devops_platform.application.interfaces.software_delivery import (
    ApplicationDatabaseBindingResolver,
    ApplicationDeploymentRepository,
    ApplicationResourceAttachmentRepository,
    ApprovedImageCatalog,
    DeliveryRetryRepository,
    DeliveryWorkQueue,
    LocalPreviewRepository,
    PreviewWebhookRepository,
    RequestFingerprint,
    TemplateCatalog,
    WebhookSignatureVerifier,
)
from devops_platform.application.project_access.bootstrap_first_admin.handler import (
    BootstrapFirstAdminHandler,
)
from devops_platform.application.projects.register_project.handler import RegisterProjectHandler
from devops_platform.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from devops_platform.application.resource_management.submit_database_request.handler import (
    RequestTemporaryDatabaseHandler,
)
from devops_platform.application.software_delivery.handle_preview_webhook.handler import (
    ProcessGithubPreviewWebhookHandler,
)
from devops_platform.domain.interfaces.project_access_directory import ProjectAccessDirectory
from devops_platform.infra.github import GitHubRepositoryAdapter
from devops_platform.infra.handlers import PLATFORM_HANDLER_REGISTRY
from devops_platform.infra.module import DeveloperPlatformModule
from devops_platform.infra.operation_progress import CurrentOperationProgressReader
from devops_platform.infra.persistence.application_bindings import (
    SQLAlchemyApplicationDatabaseBindings,
)
from devops_platform.infra.persistence.repositories.delivery import (
    SQLAlchemyApplicationDeliveryRepository,
)
from devops_platform.infra.persistence.repositories.project_access_directory import (
    SQLAlchemyProjectAccessDirectory,
)
from devops_platform.infra.persistence.repositories.project_registration import (
    SQLAlchemyProjectRegistrationRepository,
)
from devops_platform.infra.persistence.repositories.resource import SQLAlchemyResourceRepository
from devops_platform.infra.project_registration import (
    ProjectUnitOfWork,
    RegisterProjectCommandHandler,
)
from devops_platform.infra.provisioning.adapters.docker_application import DockerApplicationAdapter
from devops_platform.infra.security.approval import StaticApprovedImageCatalog
from devops_platform.infra.security.credentials import FernetResourceCredentialCipher
from devops_platform.infra.security.fingerprint import Sha256RequestFingerprint
from devops_platform.infra.security.webhooks import HmacGitHubWebhookVerifier
from devops_platform.infra.templates.catalog import FilesystemTemplateCatalog
from shared.application.interfaces.unit_of_work import UnitOfWork
from shared.db.settings import DatabaseSettings
from shared.infra.dispatch import register_handlers


class DeveloperPlatformProvider(Provider):
    """Register platform API, adapter, catalog, and action dependencies."""

    platform = provide(DeveloperPlatformModule, provides=PlatformModule, scope=Scope.REQUEST)

    @provide(scope=Scope.REQUEST)
    def operation_progress_reader(
        self,
        module: PlatformModule,
        engine: AsyncEngine,
        settings: DatabaseSettings,
    ) -> OperationProgressReader:
        return CurrentOperationProgressReader(module, engine, settings)

    def __init__(self) -> None:
        super().__init__()
        register_handlers(
            self,
            PLATFORM_HANDLER_REGISTRY,
            scope=Scope.ACTION,
            factories={
                RequestTemporaryDatabaseHandler: self.request_handler,
                ProcessGithubPreviewWebhookHandler: self.process_preview_webhook_handler,
            },
        )

    # APP-scoped configuration, catalogs, and stateless services.
    @provide(scope=Scope.APP)
    def credential_cipher(self, settings: BackendSettings) -> ResourceCredentialCipher | None:
        if settings.resource_key is None:
            return None
        return FernetResourceCredentialCipher(
            settings.resource_key.get_secret_value(), settings.resource_key_id
        )

    @provide(scope=Scope.APP)
    def approved_catalog(self, settings: BackendSettings) -> ApprovedPostgresCatalog:
        from devops_platform.application.resource_management.catalog.models import PostgresOption

        enabled = (
            settings.local_provider_enabled
            and settings.resource_key is not None
            and settings.installation_id is not None
        )
        return ApprovedPostgresCatalog(
            (
                PostgresOption(
                    requestable=enabled,
                    unavailable_reason=None if enabled else "provider_not_enabled",
                ),
            )
        )

    @provide(scope=Scope.APP)
    def templates(
        self, settings: BackendSettings
    ) -> AnyOf[FilesystemTemplateCatalog, TemplateCatalog]:
        template_root = (
            Path(settings.template_root)
            if settings.template_root is not None
            else Path(str(files("devops_platform.infra.templates") / "catalogs"))
        )
        return FilesystemTemplateCatalog(template_root)

    @provide(scope=Scope.APP)
    def images(
        self, settings: BackendSettings
    ) -> AnyOf[StaticApprovedImageCatalog, ApprovedImageCatalog]:
        return StaticApprovedImageCatalog({"local": frozenset(settings.approved_local_images)})

    @provide(scope=Scope.APP)
    def request_fingerprint(self) -> RequestFingerprint:
        return Sha256RequestFingerprint()

    @provide(scope=Scope.APP)
    def repository_provisioner(self, settings: BackendSettings) -> GitHubRepositoryAdapter | None:
        if settings.github_organization is None or settings.github_token is None:
            return None
        return GitHubRepositoryAdapter(
            settings.github_organization,
            settings.github_token.get_secret_value(),
            settings.github_api_url,
        )

    @provide(scope=Scope.APP)
    def webhook_verifier(self, settings: BackendSettings) -> WebhookSignatureVerifier | None:
        if settings.github_webhook_secret is None:
            return None
        return HmacGitHubWebhookVerifier(settings.github_webhook_secret.get_secret_value())

    @provide(scope=Scope.APP)
    def database_bindings(
        self,
        settings: BackendSettings,
        sessions: async_sessionmaker[AsyncSession],
        cipher: ResourceCredentialCipher | None,
    ) -> ApplicationDatabaseBindingResolver | None:
        if settings.installation_id is None or cipher is None:
            return None
        return SQLAlchemyApplicationDatabaseBindings(sessions, settings.installation_id, cipher)

    @provide(scope=Scope.APP)
    def deployer(
        self,
        settings: BackendSettings,
        bindings: ApplicationDatabaseBindingResolver | None,
    ) -> DockerApplicationAdapter | None:
        if not settings.approved_local_images or settings.installation_id is None:
            return None
        return DockerApplicationAdapter(
            frozenset(settings.approved_local_images),
            settings.docker_url,
            settings.postgres_image,
            settings.installation_id,
            bindings,
        )

    # ACTION-scoped persistence and transaction adapters. The shared DB provider owns
    # AsyncSession and SqlAlchemyUnitOfWork for each action.
    project_access_directory = provide(
        SQLAlchemyProjectAccessDirectory,
        provides=ProjectAccessDirectory,
        scope=Scope.ACTION,
    )
    project_registration_repository = provide(
        SQLAlchemyProjectRegistrationRepository,
        provides=ProjectRegistrationRepository,
        scope=Scope.ACTION,
    )
    resource_repository = provide(
        SQLAlchemyResourceRepository,
        provides=ResourceRepository,
        scope=Scope.ACTION,
    )
    delivery_repository = provide(
        SQLAlchemyApplicationDeliveryRepository,
        provides=AnyOf[
            SQLAlchemyApplicationDeliveryRepository,
            ApplicationCreationRepository,
            ApplicationReadRepository,
            ApplicationResourceAttachmentRepository,
            LocalPreviewRepository,
            ApplicationDeploymentRepository,
            DeliveryWorkQueue,
            PreviewWebhookRepository,
            DeliveryRetryRepository,
        ],
        scope=Scope.ACTION,
    )
    project_unit = provide(ProjectUnitOfWork, provides=UnitOfWork, scope=Scope.ACTION)
    bootstrap_first_admin = provide(BootstrapFirstAdminHandler, scope=Scope.ACTION)
    register = provide(RegisterProjectHandler, scope=Scope.ACTION)
    register_project = provide(RegisterProjectCommandHandler, scope=Scope.ACTION)

    def request_handler(
        self,
        repository: ResourceRepository,
        catalog: ApprovedPostgresCatalog,
        fingerprint: RequestFingerprint,
        settings: BackendSettings,
    ) -> RequestTemporaryDatabaseHandler:
        return RequestTemporaryDatabaseHandler(
            repository, catalog, fingerprint, settings.installation_id
        )

    def process_preview_webhook_handler(
        self,
        repository: PreviewWebhookRepository,
        images: ApprovedImageCatalog,
        verifier: WebhookSignatureVerifier | None,
        settings: BackendSettings,
    ) -> ProcessGithubPreviewWebhookHandler:
        return ProcessGithubPreviewWebhookHandler(
            repository,
            images,
            verifier,
            settings.github_allowed_repository_owner,
            settings.preview_owner_id,
            settings.preview_ttl_seconds,
        )
