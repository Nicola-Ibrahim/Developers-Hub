"""Single Taskiq scheduler definition for recurring recovery and relay tasks."""

from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource

from shared.taskiq.broker import broker, retry_schedule_source

scheduler = TaskiqScheduler(
    broker=broker,
    sources=[retry_schedule_source, LabelScheduleSource(broker)],
)
