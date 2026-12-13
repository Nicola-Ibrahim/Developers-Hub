"""Scheduled expiry recovery for temporary environment instances."""

from dishka.integrations.taskiq import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.environments.delete_instance import (
    DeleteEnvironmentInstanceCommand,
    DeleteEnvironmentInstanceHandler,
)
from hub.application.integrations.repository_provider_access import get_repository_provider_access
from hub.application.interfaces.integrations import GitHubProvider, ProviderCredentialCipher
from hub.application.shared.errors import HubApplicationError
from hub.infra.persistence.outbox import (
    SqlAlchemyDeploymentTaskScheduler,
    SqlAlchemyResourceOperationScheduler,
)
from hub.infra.persistence.repositories.builds import SQLAlchemyBuildRepository
from hub.infra.persistence.repositories.deployments import SQLAlchemyDeploymentRepository
from hub.infra.persistence.repositories.environments import (
    SQLAlchemyEnvironmentInstanceRepository,
)
from hub.infra.persistence.repositories.integrations import SQLAlchemyIntegrationRepository
from hub.infra.persistence.repositories.resource import SQLAlchemyResourceRepository
from shared.taskiq.broker import broker


@broker.task(
    task_name="developers_hub.environments.expire_instances",
    schedule=[{"interval": 60}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def expire_environment_instances(
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
) -> int:
    """Turn expired environments into durable resource/deployment cleanup requests."""
    async with sessions() as session:
        environments = SQLAlchemyEnvironmentInstanceRepository(session)
        now = await environments.current_time()
        expired = await environments.expired(now=now, limit=100)

    processed = 0
    for project_id, instance_id in expired:
        try:
            async with sessions() as session, session.begin():
                handler = DeleteEnvironmentInstanceHandler(
                    environments=SQLAlchemyEnvironmentInstanceRepository(session),
                    builds=SQLAlchemyBuildRepository(session),
                    resources=SQLAlchemyResourceRepository(session),
                    deployments=SQLAlchemyDeploymentRepository(session),
                    resource_scheduler=SqlAlchemyResourceOperationScheduler(session),
                    deployment_scheduler=SqlAlchemyDeploymentTaskScheduler(session),
                )
                await handler.execute(
                    DeleteEnvironmentInstanceCommand(
                        project_id=project_id,
                        instance_id=instance_id,
                    )
                )
            processed += 1
        except HubApplicationError as error:
            if error.code == "build_already_started":
                continue
            raise
    return processed


@broker.task(
    task_name="developers_hub.environments.cleanup_closed_pull_requests",
    schedule=[{"interval": 60}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def cleanup_closed_pull_request_previews(
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    cipher: FromDishka[ProviderCredentialCipher | None],
    github: FromDishka[GitHubProvider],
) -> int:
    """Request cleanup when GitHub confirms the preview's pull request is closed."""
    if cipher is None:
        return 0
    deleted = 0
    after = None
    while True:
        async with sessions() as session:
            previews = await SQLAlchemyEnvironmentInstanceRepository(session).preview_instances(
                after=after, limit=100
            )
        if not previews:
            return deleted
        after = previews[-1].id
        for instance in previews:
            if instance.source_repository_id is None or instance.pull_request_number is None:
                continue
            try:
                async with sessions() as session:
                    access = await get_repository_provider_access(
                        SQLAlchemyIntegrationRepository(session, cipher),
                        project_id=instance.project_id,
                        repository_id=instance.source_repository_id,
                    )
                pull_request = await github.get_pull_request(
                    access.credential,
                    access.slug,
                    instance.pull_request_number,
                )
            except HubApplicationError:
                continue
            if pull_request.state != "closed":
                continue
            try:
                async with sessions() as session, session.begin():
                    handler = DeleteEnvironmentInstanceHandler(
                        environments=SQLAlchemyEnvironmentInstanceRepository(session),
                        builds=SQLAlchemyBuildRepository(session),
                        resources=SQLAlchemyResourceRepository(session),
                        deployments=SQLAlchemyDeploymentRepository(session),
                        resource_scheduler=SqlAlchemyResourceOperationScheduler(session),
                        deployment_scheduler=SqlAlchemyDeploymentTaskScheduler(session),
                    )
                    await handler.execute(
                        DeleteEnvironmentInstanceCommand(
                            project_id=instance.project_id,
                            instance_id=instance.id,
                        )
                    )
                deleted += 1
            except HubApplicationError as error:
                if error.code == "build_already_started":
                    continue
                raise


@broker.task(
    task_name="developers_hub.environments.cleanup_pull_request_preview",
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def cleanup_pull_request_preview(
    provider_repository_id: str,
    pull_request_number: int,
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
) -> int:
    """Request durable cleanup for previews named by a verified GitHub webhook."""
    async with sessions() as session:
        repositories = await SQLAlchemyIntegrationRepository(
            session, cipher=None
        ).find_repositories_by_provider_id(provider_repository_id=provider_repository_id)

    deleted = 0
    for repository in repositories:
        async with sessions() as session:
            instances = await SQLAlchemyEnvironmentInstanceRepository(
                session
            ).preview_instances_for_pull_request(
                repository_id=repository.id,
                pull_request_number=pull_request_number,
            )
        for instance in instances:
            try:
                async with sessions() as session, session.begin():
                    handler = DeleteEnvironmentInstanceHandler(
                        environments=SQLAlchemyEnvironmentInstanceRepository(session),
                        builds=SQLAlchemyBuildRepository(session),
                        resources=SQLAlchemyResourceRepository(session),
                        deployments=SQLAlchemyDeploymentRepository(session),
                        resource_scheduler=SqlAlchemyResourceOperationScheduler(session),
                        deployment_scheduler=SqlAlchemyDeploymentTaskScheduler(session),
                    )
                    await handler.execute(
                        DeleteEnvironmentInstanceCommand(
                            project_id=instance.project_id,
                            instance_id=instance.id,
                        )
                    )
                deleted += 1
            except HubApplicationError as error:
                if error.code == "build_already_started":
                    continue
                raise
    return deleted
