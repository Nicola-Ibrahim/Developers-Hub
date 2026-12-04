"""Taskiq worker broker setup and process-scoped Dishka container lifecycle."""

from dishka.integrations.taskiq import setup_dishka
from taskiq import TaskiqEvents, TaskiqState

# Task modules must be imported in every worker process before Taskiq starts.
from devops_platform.infra.provisioning.workers import (  # noqa: F401
    application_tasks,
    resource_tasks,
)
from shared.backend.runtime import WorkerBackendRuntime
from shared.taskiq import tasks  # noqa: F401
from shared.taskiq.broker import broker

runtime = WorkerBackendRuntime()
setup_dishka(container=runtime.container, broker=broker)


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def start_runtime(_: TaskiqState) -> None:
    await runtime.start()


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def close_runtime(_: TaskiqState) -> None:
    await runtime.close()
