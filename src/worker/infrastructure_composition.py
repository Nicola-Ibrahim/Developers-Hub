"""Minimal composition root for customer VPS verification execution."""

import asyncio

from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from dishka.integrations.taskiq import TaskiqProvider
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hub.application.interfaces.infrastructure import ServerConfigurator, TerraformExecutor
from hub.infra.infrastructure.configuration_worker import CustomerVpsConfigurationProcessor
from hub.infra.infrastructure.openssh import AnsibleCustomerVpsConfigurator
from hub.infra.infrastructure.terraform_executor import AwsTerraformExecutor
from hub.infra.infrastructure.terraform_worker import TerraformRunProcessor
from hub.infra.infrastructure.verification_worker import CustomerVpsVerificationProcessor
from hub.infra.security.server_credentials import FernetServerCredentialCipher
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings
from shared.taskiq.provider import TaskiqRuntimeProvider
from worker.infrastructure_settings import InfrastructureWorkerSettings


class InfrastructureWorkerProvider(Provider):
    def __init__(self) -> None:
        super().__init__(scope=Scope.APP)

    @provide(scope=Scope.APP)
    def processor(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: InfrastructureWorkerSettings,
    ) -> CustomerVpsVerificationProcessor | None:
        if (
            settings.customer_server_credential_key is None
            or settings.customer_server_credential_key_id is None
        ):
            return None
        return CustomerVpsVerificationProcessor(
            sessions,
            FernetServerCredentialCipher(
                settings.customer_server_credential_key.get_secret_value(),
                settings.customer_server_credential_key_id,
            ),
        )

    @provide(scope=Scope.APP, provides=ServerConfigurator)
    def server_configurator(self) -> ServerConfigurator:
        return AnsibleCustomerVpsConfigurator()

    @provide(scope=Scope.APP)
    def configuration_processor(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: InfrastructureWorkerSettings,
        configurator: ServerConfigurator,
    ) -> CustomerVpsConfigurationProcessor | None:
        if (
            settings.customer_server_credential_key is None
            or settings.customer_server_credential_key_id is None
        ):
            return None
        cipher = FernetServerCredentialCipher(
            settings.customer_server_credential_key.get_secret_value(),
            settings.customer_server_credential_key_id,
        )
        return CustomerVpsConfigurationProcessor(sessions, cipher, configurator)

    @provide(scope=Scope.APP, provides=TerraformExecutor)
    def terraform_executor(self, settings: InfrastructureWorkerSettings) -> TerraformExecutor:
        return AwsTerraformExecutor(
            terraform_binary=str(settings.terraform_binary_path),
            blueprint_directory=settings.terraform_blueprint_path,
        )

    @provide(scope=Scope.APP)
    def terraform_processor(
        self,
        sessions: async_sessionmaker[AsyncSession],
        executor: TerraformExecutor,
        settings: InfrastructureWorkerSettings,
    ) -> TerraformRunProcessor | None:
        if not settings.terraform_execution_enabled:
            return None
        return TerraformRunProcessor(sessions, executor)


def make_infrastructure_worker_container() -> AsyncContainer:
    context: dict[type[object], object] = {
        DatabaseSettings: DatabaseSettings(),  # type: ignore[call-arg]
        InfrastructureWorkerSettings: InfrastructureWorkerSettings(),
        ExternalDatabase: ExternalDatabase(),
    }
    return make_async_container(
        RuntimeContext(),
        DatabaseProvider(),
        TaskiqProvider(),
        TaskiqRuntimeProvider(),
        InfrastructureWorkerProvider(),
        context=context,
        lock_factory=asyncio.Lock,
    )


async def start_worker(container: AsyncContainer) -> None:
    await container.get(AsyncEngine)
    settings = await container.get(InfrastructureWorkerSettings)
    processor = await container.get(TerraformRunProcessor | None)
    if settings.terraform_execution_enabled and processor is None:
        raise RuntimeError("Customer Terraform execution was enabled but has no processor")


async def close_worker(container: AsyncContainer) -> None:
    await container.close()
