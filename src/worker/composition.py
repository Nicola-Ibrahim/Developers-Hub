"""Minimal Taskiq process composition root."""

import asyncio
from collections.abc import Sequence

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.taskiq import TaskiqProvider
from pydantic import SecretStr, model_validator
from sqlalchemy.ext.asyncio import AsyncEngine

from backend_settings import BackendSettings
from hub.infra.credentials_provider import ResourceCredentialProvider
from hub.infra.delivery.registry_auth import is_aws_ecr_registry
from hub.infra.taskiq_runtime import HubTaskiqRuntimeProvider
from hub.infra.worker_provider import ResourceWorkerProvider
from shared.backend.providers import RuntimeContext
from shared.db.providers import DatabaseProvider, ExternalDatabase
from shared.db.settings import DatabaseSettings


class WorkerBackendSettings(BackendSettings):
    """Worker configuration without the API-only token pepper secret."""

    token_pepper: SecretStr | None = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def require_worker_docker_credentials(self) -> "WorkerBackendSettings":
        if self.rds_provider_enabled and self.rds_ca_certificate_pem is None:
            raise ValueError("Enabled AWS RDS provisioning requires the worker-only RDS CA bundle")
        if self.docker_url.startswith("https://") and any(
            value is None
            for value in (
                self.docker_tls_ca_pem,
                self.docker_tls_certificate_pem,
                self.docker_tls_private_key_pem,
            )
        ):
            raise ValueError("The resource worker requires complete Docker mutual TLS material")
        if self.build_provider_enabled and any(
            value is None
            for value in (
                self.build_tls_ca_pem,
                self.build_tls_certificate_pem,
                self.build_tls_private_key_pem,
            )
        ):
            raise ValueError("Enabled image builds require worker-only Docker TLS material")
        if (
            self.build_provider_enabled
            and not is_aws_ecr_registry(self.build_registry or "")
            and (self.build_registry_username is None or self.build_registry_password is None)
        ):
            raise ValueError("Non-ECR image builds require worker-only registry credentials")
        if (
            self.build_provider_enabled
            and is_aws_ecr_registry(self.build_registry or "")
            and (
                self.build_registry_username is not None or self.build_registry_password is not None
            )
        ):
            raise ValueError("AWS ECR authentication must use the worker AWS identity")
        if self.deployment_provider_enabled:
            if any(
                value is None
                for value in (
                    self.deployment_docker_url,
                    self.deployment_tls_ca_pem,
                    self.deployment_tls_certificate_pem,
                    self.deployment_tls_private_key_pem,
                    self.deployment_ingress_container,
                    self.deployment_routing_key,
                    self.deployment_container_runtime,
                )
            ):
                raise ValueError(
                    "Enabled deployments require worker-only mutual TLS, registry pull "
                    "configuration, ingress container, and routing key"
                )
            if not is_aws_ecr_registry(self.deployment_registry or "") and (
                self.deployment_registry_username is None
                or self.deployment_registry_password is None
            ):
                raise ValueError("Non-ECR deployments require worker-only registry credentials")
            if is_aws_ecr_registry(self.deployment_registry or "") and (
                self.deployment_registry_username is not None
                or self.deployment_registry_password is not None
            ):
                raise ValueError("AWS ECR authentication must use the worker AWS identity")
            workload_endpoint = self.deployment_docker_url
            if workload_endpoint == self.docker_url or workload_endpoint == self.build_docker_url:
                raise ValueError("Database, build, and deployment Docker endpoints must differ")
        return self


def make_worker_container(
    backend_settings: BackendSettings | None = None,
    *,
    database_settings: DatabaseSettings | None = None,
    engine: AsyncEngine | None = None,
    overrides: Sequence[Provider] = (),
) -> AsyncContainer:
    """Build only database, resource provisioning, recovery, and outbox services."""
    settings = backend_settings or WorkerBackendSettings()  # type: ignore[call-arg]
    database_config = database_settings or DatabaseSettings()  # type: ignore[call-arg]
    context: dict[type[object], object] = {
        BackendSettings: settings,
        DatabaseSettings: database_config,
        ExternalDatabase: ExternalDatabase(engine),
    }
    return make_async_container(
        RuntimeContext(),
        DatabaseProvider(),
        ResourceCredentialProvider(),
        ResourceWorkerProvider(),
        TaskiqProvider(),
        HubTaskiqRuntimeProvider(),
        *overrides,
        context=context,
        lock_factory=asyncio.Lock,
    )


async def start_worker(container: AsyncContainer) -> None:
    """Initialize lazy worker resources without connecting or applying migrations."""
    await container.get(AsyncEngine)


async def close_worker(container: AsyncContainer) -> None:
    await container.close()
