"""Taskiq scheduler entry point for isolated infrastructure recovery tasks."""

from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource

from hub.infra.infrastructure import tasks as _infrastructure_tasks  # noqa: F401
from hub.infra.infrastructure.taskiq_broker import broker

scheduler = TaskiqScheduler(broker=broker, sources=[LabelScheduleSource(broker)])
