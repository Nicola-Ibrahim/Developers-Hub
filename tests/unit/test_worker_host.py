"""Worker jobs are registered as Taskiq tasks, not polling entrypoints."""

from hub.infra.provisioning.workers.resource_tasks import (
    RESOURCE_OPERATION_TASK,
    process_resource_operation,
    reconcile_provider_state,
)
from shared.taskiq.broker import broker


def test_resource_operation_task_is_registered_with_the_shared_broker():
    assert broker.find_task(RESOURCE_OPERATION_TASK) is process_resource_operation
    assert (
        broker.find_task("devops_platform.resources.reconcile_provider_state")
        is reconcile_provider_state
    )
