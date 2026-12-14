"""Taskiq entry points for durable repository source preparation."""

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from dishka.integrations.taskiq import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.integrations.process_source_preparation import ProcessSourcePreparationHandler
from hub.application.interfaces.source_preparation import SourcePreparationExecutionQueue
from hub.infra.task_topics import SOURCE_PREPARATION_EXECUTION
from shared.outbox.repository import OutboxRepository
from shared.taskiq.broker import broker
from shared.taskiq.settings import TaskiqSettings


@broker.task(
    task_name=SOURCE_PREPARATION_EXECUTION,
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def prepare_repository_source(
    preparation_id: UUID,
    generation: int,
    worker: FromDishka[ProcessSourcePreparationHandler],
) -> None:
    await worker.process(preparation_id=preparation_id, generation=generation)


@broker.task(
    task_name="ownlayer.integrations.recover_source_preparations",
    schedule=[{"interval": 30}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def recover_source_preparations(
    queue: FromDishka[SourcePreparationExecutionQueue],
    sessions: FromDishka[async_sessionmaker[AsyncSession]],
    settings: FromDishka[TaskiqSettings],
) -> int:
    recoverable = await queue.recoverable()
    if not recoverable:
        return 0
    now = datetime.now(UTC)
    outbox = OutboxRepository()
    rearmed = 0
    async with sessions() as session, session.begin():
        for preparation_id, generation in recoverable:
            rearmed += await outbox.enqueue_or_rearm(
                session,
                SOURCE_PREPARATION_EXECUTION,
                {"preparation_id": str(preparation_id), "generation": generation},
                message_id=uuid5(
                    NAMESPACE_URL,
                    f"ownlayer:source-preparation:{preparation_id}:{generation}",
                ),
                now=now,
                cooldown=timedelta(seconds=settings.recovery_rearm_seconds),
            )
    return rearmed
