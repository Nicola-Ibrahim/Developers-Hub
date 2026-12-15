"""Hub Taskiq routing and the shared outbox relay composition."""

from datetime import timedelta

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.infra.task_topics import (
    CUSTOMER_TERRAFORM_APPLY,
    CUSTOMER_TERRAFORM_PLAN,
    CUSTOMER_VPS_CONFIGURATION,
    CUSTOMER_VPS_VERIFICATION,
)
from shared.outbox import OutboxRelay
from shared.taskiq.publisher import TaskiqOutboxPublisher
from shared.taskiq.settings import TaskiqSettings


class HubTaskiqRuntimeProvider(Provider):
    """Compose Hub task routing across its delivery and infrastructure brokers."""

    def __init__(self) -> None:
        super().__init__(scope=Scope.APP)

    @provide
    def settings(self) -> TaskiqSettings:
        return TaskiqSettings()  # type: ignore[call-arg]

    @provide
    def outbox_publisher(self) -> TaskiqOutboxPublisher:
        # Importing task modules registers their stable outbox topics before lookup.
        from hub.infra.infrastructure import tasks as _infrastructure_tasks
        from hub.infra.infrastructure.taskiq_broker import broker as infrastructure_broker
        from hub.infra.source_control import source_preparation_tasks as _source_preparation_tasks
        from shared.taskiq.broker import broker

        _ = _infrastructure_tasks
        _ = _source_preparation_tasks
        infrastructure_topics = {
            CUSTOMER_VPS_VERIFICATION,
            CUSTOMER_VPS_CONFIGURATION,
            CUSTOMER_TERRAFORM_PLAN,
            CUSTOMER_TERRAFORM_APPLY,
        }
        return TaskiqOutboxPublisher(
            lambda topic: (
                infrastructure_broker.find_task(topic)
                if topic in infrastructure_topics
                else broker.find_task(topic)
            )
        )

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
