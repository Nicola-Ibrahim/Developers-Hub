"""Taskiq worker entry point: load bounded-context task registrations then broker."""

from devops_platform.infra.provisioning.workers import (  # noqa: F401
    application_tasks,
    resource_tasks,
)
from shared.taskiq import tasks as shared_tasks  # noqa: F401
from shared.taskiq.worker import broker

__all__ = ["broker"]
