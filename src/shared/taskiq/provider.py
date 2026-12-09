"""Worker-only Taskiq adapters for shared infrastructure services."""

from datetime import timedelta

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from shared.outbox import OutboxRelay
from shared.taskiq.publisher import TaskiqOutboxPublisher
from shared.taskiq.settings import TaskiqSettings


class TaskiqRuntimeProvider(Provider):
    def __init__(self) -> None:
        super().__init__(scope=Scope.APP)

    @provide
    def settings(self) -> TaskiqSettings:
        return TaskiqSettings()  # type: ignore[call-arg]

    @provide
    def outbox_publisher(self) -> TaskiqOutboxPublisher:
        from shared.taskiq.broker import broker

        return TaskiqOutboxPublisher(broker.find_task)

    @provide
    def outbox_relay(
        self,
        sessions: async_sessionmaker[AsyncSession],
        publisher: TaskiqOutboxPublisher,
        settings: TaskiqSettings,
    ) -> OutboxRelay:
        return OutboxRelay(
            sessions,
            publisher,
            batch_size=settings.outbox_batch_size,
            lease=timedelta(seconds=settings.outbox_lease_seconds),
            retry_delay=timedelta(seconds=settings.outbox_retry_delay_seconds),
        )
