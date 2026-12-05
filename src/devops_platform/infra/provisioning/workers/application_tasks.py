"""Taskiq entry points owned by the application delivery bounded context."""

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from dishka.integrations.taskiq import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devops_platform.infra.provisioning.workers.application_host import ApplicationDeliveryHost
from devops_platform.infra.task_topics import APPLICATION_DELIVERY_STEP
from shared.outbox.repository import OutboxRepository
from shared.taskiq.broker import broker
from shared.taskiq.settings import TaskiqSettings

DELIVERY_STEP_TASK = APPLICATION_DELIVERY_STEP


@broker.task(
    task_name="devops_platform.applications.process_delivery_step",
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def process_delivery_step(
    step_id: UUID,
    host: FromDishka[ApplicationDeliveryHost],
) -> bool:
    """Execute a durable application delivery step identified by its database ID."""
    return await host.process_step(step_id)


@broker.task(
    task_name="devops_platform.applications.recover_delivery_steps",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=3,
    delay=5,
)
@inject(patch_module=True)
async def recover_delivery_steps(
    host: FromDishka[ApplicationDeliveryHost],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    """Requeue due SQL work through the transactional outbox after broker loss/restarts."""
    step_ids = await host.due_delivery_step_ids()
    if not step_ids:
        return 0
    outbox = OutboxRepository()
    now = datetime.now(UTC)
    cooldown = timedelta(seconds=settings.recovery_rearm_seconds)
    async with sessions() as session, session.begin():
        for step_id, attempts in step_ids:
            await outbox.enqueue_or_rearm(
                session,
                DELIVERY_STEP_TASK,
                {"step_id": str(step_id)},
                message_id=uuid5(NAMESPACE_URL, f"devops-hub:delivery-step:{step_id}:{attempts}"),
                now=now,
                cooldown=cooldown,
            )
    return len(step_ids)
