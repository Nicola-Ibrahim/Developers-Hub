"""Taskiq worker broker setup and process-scoped Dishka container lifecycle."""

from dishka.integrations.taskiq import setup_dishka
from taskiq import TaskiqEvents, TaskiqState

from shared.taskiq.broker import broker
from worker.composition import close_worker, make_worker_container, start_worker

__all__ = ["broker"]

container = make_worker_container()
setup_dishka(container=container, broker=broker)


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def start_runtime(_: TaskiqState) -> None:
    await start_worker(container)


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def close_runtime(_: TaskiqState) -> None:
    await close_worker(container)
