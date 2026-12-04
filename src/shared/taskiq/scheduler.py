"""Single Taskiq scheduler definition for recurring recovery and relay tasks."""

from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource

# Import task definitions before creating the scheduler so LabelScheduleSource
# sees the complete registry. Subdomain modules retain ownership of task logic.
from devops_platform.infra.provisioning.workers import (  # noqa: F401
    application_tasks,
    resource_tasks,
)
from shared.taskiq import tasks  # noqa: F401
from shared.taskiq.broker import broker, retry_schedule_source

scheduler = TaskiqScheduler(
    broker=broker,
    sources=[retry_schedule_source, LabelScheduleSource(broker)],
)
