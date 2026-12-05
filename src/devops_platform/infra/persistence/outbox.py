"""Transactional outbox messages owned by Developer Platform persistence."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from devops_platform.infra.task_topics import APPLICATION_DELIVERY_STEP, RESOURCE_OPERATION
from shared.outbox.repository import OutboxRepository


async def enqueue_resource_operation(
    session: AsyncSession, operation_id: UUID, available_at: datetime
) -> None:
    await OutboxRepository().enqueue(
        session,
        RESOURCE_OPERATION,
        {"operation_id": str(operation_id)},
        available_at=available_at,
    )


async def enqueue_delivery_step(
    session: AsyncSession, step_id: UUID, available_at: datetime
) -> None:
    await OutboxRepository().enqueue(
        session,
        APPLICATION_DELIVERY_STEP,
        {"step_id": str(step_id)},
        available_at=available_at,
    )
