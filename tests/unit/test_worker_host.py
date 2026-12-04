"""Worker jobs are registered as Taskiq tasks, not polling entrypoints."""

from devops_platform.infra.provisioning.workers.resource_tasks import (
    RESOURCE_OPERATION_TASK,
    process_resource_operation,
)
from shared.taskiq.broker import broker


def test_resource_operation_task_is_registered_with_the_shared_broker():
    assert broker.find_task(RESOURCE_OPERATION_TASK) is process_resource_operation
