"""Taskiq worker entry point: load bounded-context task registrations then broker."""

from hub.infra.delivery import build_tasks, deployment_tasks, environment_tasks  # noqa: F401
from hub.infra.provisioning.workers import (  # noqa: F401
    resource_tasks,
)
from hub.infra.source_control import source_preparation_tasks  # noqa: F401
from shared.taskiq import tasks as shared_tasks  # noqa: F401
from shared.taskiq.worker import broker

__all__ = ["broker"]
