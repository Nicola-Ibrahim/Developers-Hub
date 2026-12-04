"""Worker-only Taskiq adapters for shared infrastructure services."""

from datetime import timedelta

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from shared.outbox import OutboxRelay
from shared.taskiq.publisher import TaskiqOutboxPublisher
from shared.taskiq.settings import TaskiqSettings


class TaskiqRuntimeProvider(Provider):
    @provide(scope=Scope.APP)
    def settings(self) -> TaskiqSettings:
        return TaskiqSettings()

    @provide(scope=Scope.APP)
    def outbox_publisher(self) -> TaskiqOutboxPublisher:
        # Imports are deferred to the worker composition path so the HTTP API
        # does not load task handlers or depend on Redis.
        from devops_platform.infra.provisioning.workers.application_tasks import (
            process_delivery_step,
        )
        from devops_platform.infra.provisioning.workers.resource_tasks import (
            process_resource_operation,
        )

        return TaskiqOutboxPublisher(
            {
                "devops_platform.applications.process_delivery_step": process_delivery_step,
                "devops_platform.resources.process_operation": process_resource_operation,
            }
        )

    @provide(scope=Scope.APP)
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
