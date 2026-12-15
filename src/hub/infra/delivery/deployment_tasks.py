"""Taskiq entry points and recovery wake-ups for Hub-managed deployments."""

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from dishka.integrations.taskiq import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.delivery.deployments.process_customer_deployment import (
    CustomerWorkflowDeploymentWorker,
)
from hub.application.delivery.deployments.process_deployment import DeploymentWorkerHandler
from hub.application.environments.process_preview_deployment import (
    ProcessPreviewDeploymentHandler,
)
from hub.application.interfaces.delivery import DeploymentExecutionQueue
from hub.domain.resources.target import InfrastructureTarget
from hub.infra.persistence.outbox import (
    SqlAlchemyDeploymentTaskScheduler,
    preview_deployment_message_id,
)
from hub.infra.persistence.repositories.builds import SQLAlchemyBuildRepository
from hub.infra.persistence.repositories.deployments import SQLAlchemyDeploymentRepository
from hub.infra.persistence.repositories.environments import (
    SQLAlchemyEnvironmentInstanceRepository,
)
from hub.infra.task_topics import (
    CUSTOMER_DEPLOYMENT_EXECUTION,
    DEPLOYMENT_EXECUTION,
    PREVIEW_DEPLOYMENT,
)
from shared.outbox.repository import OutboxRepository
from shared.taskiq.broker import broker
from shared.taskiq.settings import TaskiqSettings


@broker.task(
    task_name=DEPLOYMENT_EXECUTION,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def process_deployment(
    deployment_id: UUID,
    generation: int,
    worker: FromDishka[DeploymentWorkerHandler],
) -> None:
    """Claim and execute the specified deployment generation from the ledger."""
    await worker.process(deployment_id=deployment_id, generation=generation)


@broker.task(
    task_name=CUSTOMER_DEPLOYMENT_EXECUTION,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def process_customer_deployment(
    deployment_id: UUID,
    generation: int,
    worker: FromDishka[CustomerWorkflowDeploymentWorker],
    version: int | None = None,
) -> None:
    """Dispatch or poll one accepted customer-owned deployment."""
    await worker.process(deployment_id=deployment_id, generation=generation, version=version)


@broker.task(
    task_name="developers_hub.delivery.recover_customer_deployments",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_customer_deployments(
    queue: FromDishka[DeploymentExecutionQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Rearm durable polls for active customer-owned deployment workflows."""
    recoverable = await queue.recoverable_external_deployments()
    if not recoverable:
        return 0
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    outbox = OutboxRepository()
    rearmed = 0
    async with sessions() as session, session.begin():
        for deployment_id, generation in recoverable:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                CUSTOMER_DEPLOYMENT_EXECUTION,
                {"deployment_id": str(deployment_id), "generation": generation},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"developers-hub:customer-deployment:{deployment_id}:{generation}",
                ),
                now=now,
                cooldown=cooldown,
            )
    return rearmed


@broker.task(
    task_name="developers_hub.delivery.recover_deployments",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_deployments(
    queue: FromDishka[DeploymentExecutionQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Rearm durable deployment work whose wake-up was lost or claim expired."""
    recoverable = await queue.recoverable_deployments()
    if not recoverable:
        return 0
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    outbox = OutboxRepository()
    rearmed = 0
    async with sessions() as session, session.begin():
        for deployment_id, generation in recoverable:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                DEPLOYMENT_EXECUTION,
                {"deployment_id": str(deployment_id), "generation": generation},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"developers-hub:deployment:{deployment_id}:{generation}",
                ),
                now=now,
                cooldown=cooldown,
            )
    return rearmed


@broker.task(
    task_name=PREVIEW_DEPLOYMENT,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def deploy_preview(
    project_id: UUID,
    environment_id: UUID,
    build_id: UUID,
    target: FromDishka[InfrastructureTarget],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
) -> None:
    """Materialize the accepted preview plan after build and dependencies are ready."""
    async with sessions() as session, session.begin():
        handler = ProcessPreviewDeploymentHandler(
            builds=SQLAlchemyBuildRepository(session),
            deployments=SQLAlchemyDeploymentRepository(session),
            environments=SQLAlchemyEnvironmentInstanceRepository(session),
            scheduler=SqlAlchemyDeploymentTaskScheduler(session),
            target=target,
        )
        await handler.process(
            project_id=project_id,
            environment_id=environment_id,
            build_id=build_id,
        )


@broker.task(
    task_name="developers_hub.environments.recover_preview_deployments",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_preview_deployments(
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Rearm the accepted preview handoff if broker delivery or execution was lost."""
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    outbox = OutboxRepository()
    rearmed = 0
    after: UUID | None = None
    while True:
        async with sessions() as session, session.begin():
            repository = SQLAlchemyEnvironmentInstanceRepository(session)
            previews = await repository.preview_instances(after=after, limit=100)
            if not previews:
                return rearmed
            after = previews[-1].id
            for environment in previews:
                if (
                    not environment.preview_deployment_is_ready
                    or environment.build_id is None
                    or environment.expires_at <= now
                ):
                    continue
                rearmed += await outbox.enqueue_or_rearm(
                    session,
                    PREVIEW_DEPLOYMENT,
                    {
                        "project_id": str(environment.project_id),
                        "environment_id": str(environment.id),
                        "build_id": str(environment.build_id),
                    },
                    message_id=preview_deployment_message_id(environment.id, environment.build_id),
                    now=now,
                    cooldown=cooldown,
                )
