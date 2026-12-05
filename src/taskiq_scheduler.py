"""Taskiq scheduler entry point loading task registrations from each context."""

from devops_platform.infra.provisioning.workers import (  # noqa: F401
    application_tasks,
    resource_tasks,
)
from shared.taskiq import tasks as shared_tasks  # noqa: F401
from shared.taskiq.scheduler import scheduler

__all__ = ["scheduler"]
