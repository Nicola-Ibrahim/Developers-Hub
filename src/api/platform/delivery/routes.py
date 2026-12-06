"""Project-scoped workflow and deployment routes backed by GitHub Actions."""

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Query, status

from api.core.dependencies import ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.platform.delivery.schemas import (
    DeploymentView,
    WorkflowActionAccepted,
    WorkflowDispatchRequest,
    WorkflowLogView,
    WorkflowRunView,
    WorkflowView,
)
from hub.application.delivery.cancel_workflow.command import CancelWorkflow
from hub.application.delivery.get_deployment.query import GetDeployment
from hub.application.delivery.get_workflow_logs.query import GetWorkflowLogs
from hub.application.delivery.get_workflow_run.query import GetWorkflowRun
from hub.application.delivery.list_deployments.query import ListDeployments
from hub.application.delivery.list_workflow_runs.query import ListWorkflowRuns
from hub.application.delivery.list_workflows.query import ListWorkflows
from hub.application.delivery.retry_workflow.command import RetryWorkflow
from hub.application.delivery.trigger_workflow.command import TriggerWorkflow
from hub.application.interfaces.module import PlatformModule

router = APIRouter(tags=["delivery"])


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/workflows",
    response_model=list[WorkflowView],
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_workflows(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> list[WorkflowView]:
    result = await module.query(ListWorkflows(project_id=project_id, repository_id=repository_id))
    return result.on_match(
        lambda values: [WorkflowView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/workflow-runs",
    response_model=list[WorkflowRunView],
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_workflow_runs(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
    workflow_id: Annotated[str | None, Query(max_length=20, pattern=r"^[0-9]+$")] = None,
) -> list[WorkflowRunView]:
    result = await module.query(
        ListWorkflowRuns(
            project_id=project_id,
            repository_id=repository_id,
            workflow_id=workflow_id,
        )
    )
    return result.on_match(
        lambda values: [WorkflowRunView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/workflow-runs/{run_id}",
    response_model=WorkflowRunView,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_workflow_run(
    project_id: UUID,
    repository_id: UUID,
    run_id: str,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> WorkflowRunView:
    result = await module.query(
        GetWorkflowRun(
            project_id=project_id,
            repository_id=repository_id,
            run_id=run_id,
        )
    )
    return result.on_match(
        lambda value: WorkflowRunView.model_validate(asdict(value)), raise_application_error
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/workflow-runs/{run_id}/logs",
    response_model=list[WorkflowLogView],
    responses=error_responses(401, 403, 404, 413, 503),
)
@inject
async def get_workflow_logs(
    project_id: UUID,
    repository_id: UUID,
    run_id: str,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> list[WorkflowLogView]:
    result = await module.query(
        GetWorkflowLogs(
            project_id=project_id,
            repository_id=repository_id,
            run_id=run_id,
        )
    )
    return result.on_match(
        lambda logs: [WorkflowLogView(name=name, content=content) for name, content in logs],
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/workflows/{workflow_id}/dispatch",
    response_model=WorkflowActionAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def trigger_workflow(
    project_id: UUID,
    repository_id: UUID,
    workflow_id: str,
    body: WorkflowDispatchRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> WorkflowActionAccepted:
    result = await module.execute(
        TriggerWorkflow(
            project_id=project_id,
            repository_id=repository_id,
            workflow_id=workflow_id,
            branch=body.branch,
            inputs=body.inputs,
        )
    )
    result.on_match(lambda _: None, raise_application_error)
    return WorkflowActionAccepted(repository_id=repository_id)


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/workflow-runs/{run_id}/retry",
    response_model=WorkflowActionAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def retry_workflow(
    project_id: UUID,
    repository_id: UUID,
    run_id: str,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> WorkflowActionAccepted:
    result = await module.execute(
        RetryWorkflow(
            project_id=project_id,
            repository_id=repository_id,
            run_id=run_id,
        )
    )
    result.on_match(lambda _: None, raise_application_error)
    return WorkflowActionAccepted(repository_id=repository_id)


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/workflow-runs/{run_id}/cancel",
    response_model=WorkflowActionAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def cancel_workflow(
    project_id: UUID,
    repository_id: UUID,
    run_id: str,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> WorkflowActionAccepted:
    result = await module.execute(
        CancelWorkflow(
            project_id=project_id,
            repository_id=repository_id,
            run_id=run_id,
        )
    )
    result.on_match(lambda _: None, raise_application_error)
    return WorkflowActionAccepted(repository_id=repository_id)


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/deployments",
    response_model=list[DeploymentView],
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_deployments(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> list[DeploymentView]:
    result = await module.query(ListDeployments(project_id=project_id, repository_id=repository_id))
    return result.on_match(
        lambda values: [DeploymentView.model_validate(asdict(value)) for value in values],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/deployments/{deployment_id}",
    response_model=DeploymentView,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_deployment(
    project_id: UUID,
    repository_id: UUID,
    deployment_id: str,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> DeploymentView:
    result = await module.query(
        GetDeployment(
            project_id=project_id,
            repository_id=repository_id,
            deployment_id=deployment_id,
        )
    )
    return result.on_match(
        lambda value: DeploymentView.model_validate(asdict(value)), raise_application_error
    )
