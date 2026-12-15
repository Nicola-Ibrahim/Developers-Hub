"""Taskiq scheduler entry point loading task registrations from each context."""

from hub.infra.delivery import build_tasks, deployment_tasks, environment_tasks  # noqa: F401
from hub.infra.provisioning.workers import (  # noqa: F401
    resource_tasks,
)
from hub.infra.source_control import source_preparation_tasks  # noqa: F401
from shared.taskiq import tasks as shared_tasks  # noqa: F401
from shared.taskiq.scheduler import scheduler

__all__ = ["scheduler"]
