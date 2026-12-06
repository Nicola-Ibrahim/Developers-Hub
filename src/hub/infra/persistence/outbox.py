"""Transactional outbox publisher for durable resource operations."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from hub.infra.task_topics import RESOURCE_OPERATION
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
