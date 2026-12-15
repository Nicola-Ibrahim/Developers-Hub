"""Taskiq entry points and recovery wake-ups for durable image builds."""

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from dishka.integrations.taskiq import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.delivery.builds.process_build import BuildWorkerHandler
from hub.application.delivery.builds.process_customer_build import CustomerWorkflowBuildWorker
from hub.application.interfaces.delivery import BuildExecutionQueue
from hub.infra.task_topics import (
    BUILD_EXECUTION,
    CUSTOMER_BUILD_CANCELLATION,
    CUSTOMER_BUILD_EXECUTION,
)
from shared.outbox.repository import OutboxRepository
from shared.taskiq.broker import broker
from shared.taskiq.settings import TaskiqSettings


@broker.task(
    task_name=BUILD_EXECUTION,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def process_build(
    build_id: UUID,
    generation: int,
    worker: FromDishka[BuildWorkerHandler],
) -> None:
    """Claim and run exactly the accepted build generation from the ledger."""
    await worker.process(build_id=build_id, generation=generation)


@broker.task(
    task_name=CUSTOMER_BUILD_EXECUTION,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def process_customer_build(
    build_id: UUID,
    generation: int,
    worker: FromDishka[CustomerWorkflowBuildWorker],
    version: int | None = None,
) -> None:
    """Dispatch or poll one accepted customer-owned workflow build."""
    await worker.process(build_id=build_id, generation=generation, version=version)


@broker.task(
    task_name=CUSTOMER_BUILD_CANCELLATION,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def cancel_customer_build(
    build_id: UUID,
    generation: int,
    worker: FromDishka[CustomerWorkflowBuildWorker],
) -> None:
    """Cancel the exact persisted customer workflow run, then verify termination."""
    await worker.cancel(build_id=build_id, generation=generation)


@broker.task(
    task_name="developers_hub.delivery.recover_builds",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_builds(
    queue: FromDishka[BuildExecutionQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Rearm durable wake-ups for queued builds and builds with expired claims."""
    recoverable = await queue.recoverable_builds()
    if not recoverable:
        return 0
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    outbox = OutboxRepository()
    rearmed = 0
    async with sessions() as session, session.begin():
        for build_id, generation in recoverable:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                BUILD_EXECUTION,
                {"build_id": str(build_id), "generation": generation},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"developers-hub:build:{build_id}:{generation}",
                ),
                now=now,
                cooldown=cooldown,
            )
    return rearmed


@broker.task(
    task_name="developers_hub.delivery.recover_customer_builds",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_customer_builds(
    queue: FromDishka[BuildExecutionQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Rearm durable polls for active customer-owned workflow builds."""
    recoverable = await queue.recoverable_external_builds()
    if not recoverable:
        return 0
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    outbox = OutboxRepository()
    rearmed = 0
    async with sessions() as session, session.begin():
        for build_id, generation in recoverable:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                CUSTOMER_BUILD_EXECUTION,
                {"build_id": str(build_id), "generation": generation},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"developers-hub:build:{build_id}:{generation}",
                ),
                now=now,
                cooldown=cooldown,
            )
    return rearmed


@broker.task(
    task_name="developers_hub.delivery.recover_customer_build_cancellations",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_customer_build_cancellations(
    queue: FromDishka[BuildExecutionQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Rearm durable cancellation checks until GitHub confirms the run is terminal."""
    recoverable = await queue.recoverable_external_cancellations()
    if not recoverable:
        return 0
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    outbox = OutboxRepository()
    rearmed = 0
    async with sessions() as session, session.begin():
        for build_id, generation in recoverable:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                CUSTOMER_BUILD_CANCELLATION,
                {"build_id": str(build_id), "generation": generation},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"developers-hub:customer-build-cancel:{build_id}:{generation}",
                ),
                now=now,
                cooldown=cooldown,
            )
    return rearmed
