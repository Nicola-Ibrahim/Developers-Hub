import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from hub.application.delivery.deployments.get_deployment_logs import (
    GetDeploymentLogsHandler,
    GetDeploymentLogsQuery,
)
from hub.application.delivery.deployments.get_managed_deployment import ManagedDeploymentResult
from hub.application.shared.errors import HubApplicationError
from hub.domain.delivery.deployment import DeploymentStatus


def result(project_id, repository_id, deployment_id):
    return ManagedDeploymentResult(
        id=deployment_id,
        project_id=project_id,
        repository_id=repository_id,
        environment_id=uuid4(),
        build_id=uuid4(),
        source_commit_sha="a" * 40,
        status=DeploymentStatus.READY,
        generation=2,
        attempts=1,
        created_at=datetime(2026, 12, 12, tzinfo=UTC),
        started_at=datetime(2026, 12, 12, tzinfo=UTC),
        ready_at=datetime(2026, 12, 12, tzinfo=UTC),
        completed_at=None,
        endpoint="https://preview.example.test",
        failure_code=None,
    )


class DeploymentReader:
    def __init__(self, value):
        self.value = value
        self.request = None

    async def get_result(self, **kwargs):
        self.request = kwargs
        return self.value


class DeploymentLogs:
    def __init__(self, content):
        self.content = content
        self.request = None

    async def get_logs(self, **kwargs):
        self.request = kwargs
        return self.content


def test_deployment_logs_use_project_repository_and_generation_scoped_reader():
    project_id, repository_id, deployment_id = uuid4(), uuid4(), uuid4()
    deployments = DeploymentReader(result(project_id, repository_id, deployment_id))
    logs = DeploymentLogs("application started\n")
    handler = GetDeploymentLogsHandler(deployments, logs)

    deployment_logs = asyncio.run(
        handler.execute(
            GetDeploymentLogsQuery(
                project_id=project_id,
                repository_id=repository_id,
                deployment_id=deployment_id,
            )
        )
    )

    expected_scope = {
        "project_id": project_id,
        "repository_id": repository_id,
        "deployment_id": deployment_id,
    }
    assert deployments.request == expected_scope
    assert logs.request == expected_scope
    assert deployment_logs.generation == 2
    assert deployment_logs.content == "application started\n"


def test_deployment_logs_hide_nonexistent_or_cross_repository_deployments():
    deployments = DeploymentReader(None)
    logs = DeploymentLogs("must not be read")
    handler = GetDeploymentLogsHandler(deployments, logs)

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            handler.execute(
                GetDeploymentLogsQuery(
                    project_id=uuid4(), repository_id=uuid4(), deployment_id=uuid4()
                )
            )
        )

    assert error.value.code == "deployment_not_found"
    assert logs.request is None
