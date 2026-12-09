"""Taskiq entry points owned by the resource provisioning bounded context."""

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from dishka.integrations.taskiq import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.interfaces.resources import ProvisioningQueue
from hub.application.resource_management.workers.resource_operations.handler import (
    ResourceWorkerHandler,
)
from hub.infra.task_topics import RESOURCE_OPERATION
from shared.outbox.repository import OutboxRepository
from shared.taskiq.broker import broker
from shared.taskiq.settings import TaskiqSettings

RESOURCE_OPERATION_TASK = RESOURCE_OPERATION


@broker.task(
    task_name=RESOURCE_OPERATION_TASK,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def process_resource_operation(
    operation_id: UUID,
    worker: FromDishka[ResourceWorkerHandler],
) -> None:
    """Process one durable resource operation identified by its ledger ID."""
    await worker.process(operation_id)


@broker.task(
    task_name="devops_platform.resources.recover_operations",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_resource_operations(
    queue: FromDishka[ProvisioningQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Persist bounded wake-ups for due or lease-expired operations."""
    operation_ids = await queue.recoverable_operation_ids()
    if not operation_ids:
        return 0
    outbox = OutboxRepository()
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    rearmed = 0
    async with sessions() as session, session.begin():
        for operation_id, attempts in operation_ids:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                RESOURCE_OPERATION_TASK,
                {"operation_id": str(operation_id)},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"devops-hub:resource-operation:{operation_id}:{attempts}",
                ),
                now=now,
                cooldown=cooldown,
            )
    return rearmed


@broker.task(
    task_name="devops_platform.resources.sweep_expired",
    schedule=[{"interval": 60}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def sweep_expired_resources(queue: FromDishka[ProvisioningQueue]) -> None:
    """Schedule expired-resource cleanup independently of individual work items."""
    await queue.sweep()
