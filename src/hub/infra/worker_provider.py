"""Bind resource worker dependencies at the worker process boundary."""

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from backend_settings import BackendSettings
from hub.application.interfaces.resources import (
    LocalDatabaseProvider,
    ProvisioningQueue,
    ResourceCredentialCipher,
)
from hub.application.resource_management.workers.resource_operations.handler import (
    ResourceWorkerHandler,
)
from hub.domain.resource_management.operation import OperationRetryPolicy
from hub.infra.persistence.repositories.worker_queue import (
    PostgresResourceEffectGuard,
    SqlAlchemyProvisioningQueue,
)
from hub.infra.provisioning.adapters.docker_postgres import DockerPostgresProvider


class ResourceWorkerProvider(Provider):
    @provide(scope=Scope.APP)
    def provisioning_queue(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: BackendSettings,
        cipher: ResourceCredentialCipher | None,
        retry_policy: OperationRetryPolicy,
    ) -> ProvisioningQueue:
        if (
            not settings.local_provider_enabled
            or settings.installation_id is None
            or cipher is None
        ):
            raise RuntimeError("Local resource provisioning is not configured")
        return SqlAlchemyProvisioningQueue(
            sessions, settings.installation_id, cipher, settings.resource_key_id, retry_policy
        )

    @provide(scope=Scope.APP)
    def operation_retry_policy(self) -> OperationRetryPolicy:
        return OperationRetryPolicy()

    @provide(scope=Scope.APP)
    def local_database_provider(self, settings: BackendSettings) -> LocalDatabaseProvider:
        if not settings.local_provider_enabled or settings.installation_id is None:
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
