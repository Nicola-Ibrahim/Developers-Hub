"""Project-scoped workflow and deployment routes backed by GitHub Actions."""

from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Query, Request, status
from fastapi.responses import StreamingResponse

from api.core.dependencies import ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.hub.delivery.progress import stream_delivery_progress
from api.hub.delivery.schemas import (
    BranchView,
    BuildAcceptedView,
    BuildActionView,
    BuildLogsView,
    BuildRequest,
    BuildView,
    DeploymentAcceptedView,
    DeploymentDeletionView,
    DeploymentLogsView,
    DeploymentRequest,
    DeploymentView,
    ManagedDeploymentView,
    PromoteDeploymentRequest,
    PullRequestView,
    SourceRevisionView,
    WorkflowActionAccepted,
    WorkflowDispatchRequest,
    WorkflowLogView,
    WorkflowRunView,
    WorkflowView,
)
from hub.application.delivery.builds.cancel_build import CancelBuildCommand
from hub.application.delivery.builds.get_build import GetBuildQuery
from hub.application.delivery.builds.get_build_logs import GetBuildLogsQuery
from hub.application.delivery.builds.list_builds import ListBuildsQuery
from hub.application.delivery.builds.request_build import RequestBuildCommand
from hub.application.delivery.builds.retry_build import RetryBuildCommand
from hub.application.delivery.deployments.delete_deployment import DeleteDeploymentCommand
from hub.application.delivery.deployments.get_deployment import GetProviderDeploymentQuery
from hub.application.delivery.deployments.get_deployment_logs import GetDeploymentLogsQuery
from hub.application.delivery.deployments.get_managed_deployment import GetManagedDeploymentQuery
from hub.application.delivery.deployments.list_deployments import ListProviderDeploymentsQuery
from hub.application.delivery.deployments.list_managed_deployments import (
    ListManagedDeploymentsQuery,
)
from hub.application.delivery.deployments.promote_deployment import PromoteDeploymentCommand
from hub.application.delivery.deployments.request_deployment import RequestDeploymentCommand
from hub.application.delivery.deployments.request_persistent_deployment import (
    RequestPersistentDeploymentCommand,
)
from hub.application.delivery.workflows.cancel_workflow import CancelWorkflowCommand
from hub.application.delivery.workflows.get_pull_request import GetPullRequestQuery
from hub.application.delivery.workflows.get_workflow_logs import GetWorkflowLogsQuery
from hub.application.delivery.workflows.get_workflow_run import GetWorkflowRunQuery
from hub.application.delivery.workflows.list_branches import ListBranchesQuery
from hub.application.delivery.workflows.list_pull_requests import ListPullRequestsQuery
from hub.application.delivery.workflows.list_workflow_runs import ListWorkflowRunsQuery
from hub.application.delivery.workflows.list_workflows import ListWorkflowsQuery
from hub.application.delivery.workflows.resolve_source_revision import ResolveSourceRevisionQuery
from hub.application.delivery.workflows.retry_workflow import RetryWorkflowCommand
from hub.application.delivery.workflows.trigger_workflow import TriggerWorkflowCommand
from hub.contracts import HubFacade

router = APIRouter(tags=["delivery"])


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/managed-deployments",
    response_model=list[ManagedDeploymentView],
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def list_managed_deployments(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ManagedDeploymentView]:
    query = ListManagedDeploymentsQuery(
        project_id=project_id,
        repository_id=repository_id,
        limit=limit,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: [
            ManagedDeploymentView.model_validate(item.model_dump()) for item in value.items
        ],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/managed-deployments/{deployment_id}",
    response_model=ManagedDeploymentView,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def get_managed_deployment(
    project_id: UUID,
    repository_id: UUID,
    deployment_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ManagedDeploymentView:
    query = GetManagedDeploymentQuery(
        project_id=project_id,
        repository_id=repository_id,
        deployment_id=deployment_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: ManagedDeploymentView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/managed-deployments/{deployment_id}/events",
    response_class=StreamingResponse,
    response_model=None,
    responses={
        200: {
            "description": "Server-sent managed deployment status snapshots",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        **error_responses(401, 403, 404, 422, 503),
    },
    summary="Stream managed deployment progress",
    description=(
        "Streams committed snapshots from the project and repository scoped Get query. "
        "Access is rechecked on every poll; reconnects may skip intermediate states."
    ),
)
@inject
async def managed_deployment_events(
    project_id: UUID,
    repository_id: UUID,
    deployment_id: UUID,
    request: Request,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    query = GetManagedDeploymentQuery(
        project_id=project_id,
        repository_id=repository_id,
        deployment_id=deployment_id,
    )

    async def fetch_snapshot() -> ManagedDeploymentView:
        result = await module.query(query)
        value = result.on_match(lambda item: item, raise_application_error)
        return ManagedDeploymentView.model_validate(value.model_dump())

    return await stream_delivery_progress(
        request=request,
        fetch_snapshot=fetch_snapshot,
        terminal_statuses=frozenset({"ready", "failed", "cancelled", "deleted"}),
        last_event_id=last_event_id,
        resource_name="deployment",
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/managed-deployments/{deployment_id}/logs",
    response_model=DeploymentLogsView,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def get_managed_deployment_logs(
    project_id: UUID,
    repository_id: UUID,
    deployment_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> DeploymentLogsView:
    query = GetDeploymentLogsQuery(
        project_id=project_id,
        repository_id=repository_id,
        deployment_id=deployment_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: DeploymentLogsView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.delete(
    "/projects/{project_id}/deployments/{deployment_id}",
    response_model=DeploymentDeletionView,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def delete_managed_deployment(
    project_id: UUID,
    deployment_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> DeploymentDeletionView:
    command = DeleteDeploymentCommand(project_id=project_id, deployment_id=deployment_id)
    result = await module.execute(command)
    return result.on_match(
        lambda value: DeploymentDeletionView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/deployments",
    response_model=DeploymentAcceptedView,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def request_managed_deployment(
    project_id: UUID,
    repository_id: UUID,
    build_id: UUID,
    request: DeploymentRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> DeploymentAcceptedView:
    command = RequestDeploymentCommand(
        project_id=project_id,
        repository_id=repository_id,
        build_id=build_id,
        **request.model_dump(),
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: DeploymentAcceptedView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/services/{service_id}/builds/{build_id}/environments/{environment_id}/deployments",
    response_model=DeploymentAcceptedView,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def request_persistent_deployment(
    project_id: UUID,
    repository_id: UUID,
    service_id: UUID,
    build_id: UUID,
    environment_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> DeploymentAcceptedView:
    command = RequestPersistentDeploymentCommand(
        project_id=project_id,
        repository_id=repository_id,
        service_id=service_id,
        build_id=build_id,
        environment_id=environment_id,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: DeploymentAcceptedView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.post(
    "/projects/{project_id}/deployments/{deployment_id}/promote",
    response_model=DeploymentAcceptedView,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def promote_deployment(
    project_id: UUID,
    deployment_id: UUID,
    request: PromoteDeploymentRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> DeploymentAcceptedView:
    command = PromoteDeploymentCommand(
        project_id=project_id,
        deployment_id=deployment_id,
        production_environment_id=request.production_environment_id,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: DeploymentAcceptedView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/builds",
    response_model=list[BuildView],
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def list_builds(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[BuildView]:
    query = ListBuildsQuery(project_id=project_id, repository_id=repository_id, limit=limit)
    result = await module.query(query)
    return result.on_match(
        lambda value: [BuildView.model_validate(item.model_dump()) for item in value.items],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/builds/{build_id}",
    response_model=BuildView,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def get_build(
    project_id: UUID,
    repository_id: UUID,
    build_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> BuildView:
    query = GetBuildQuery(
        project_id=project_id,
        repository_id=repository_id,
        build_id=build_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: BuildView.model_validate(value.model_dump()), raise_application_error
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/events",
    response_class=StreamingResponse,
    response_model=None,
    responses={
        200: {
            "description": "Server-sent build status snapshots",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        **error_responses(401, 403, 404, 422, 503),
    },
    summary="Stream build progress",
    description=(
        "Streams committed snapshots from the project and repository scoped Get query. "
        "Access is rechecked on every poll; reconnects may skip intermediate states."
    ),
)
@inject
async def build_events(
    project_id: UUID,
    repository_id: UUID,
    build_id: UUID,
    request: Request,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    query = GetBuildQuery(project_id=project_id, repository_id=repository_id, build_id=build_id)

    async def fetch_snapshot() -> BuildView:
        result = await module.query(query)
        value = result.on_match(lambda item: item, raise_application_error)
        return BuildView.model_validate(value.model_dump())

    return await stream_delivery_progress(
        request=request,
        fetch_snapshot=fetch_snapshot,
        terminal_statuses=frozenset({"succeeded", "failed", "cancelled"}),
        last_event_id=last_event_id,
        resource_name="build",
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/logs",
    response_model=BuildLogsView,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_build_logs(
    project_id: UUID,
    repository_id: UUID,
    build_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> BuildLogsView:
    query = GetBuildLogsQuery(
        project_id=project_id,
        repository_id=repository_id,
        build_id=build_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: BuildLogsView.model_validate(value.model_dump()), raise_application_error
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/cancel",
    response_model=BuildActionView,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def cancel_build(
    project_id: UUID,
    repository_id: UUID,
    build_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> BuildActionView:
    command = CancelBuildCommand(
        project_id=project_id,
        repository_id=repository_id,
        build_id=build_id,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: BuildActionView.model_validate(value.model_dump()), raise_application_error
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/retry",
    response_model=BuildActionView,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def retry_build(
    project_id: UUID,
    repository_id: UUID,
    build_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> BuildActionView:
    command = RetryBuildCommand(
        project_id=project_id,
        repository_id=repository_id,
        build_id=build_id,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: BuildActionView.model_validate(value.model_dump()), raise_application_error
    )


@router.post(
    "/projects/{project_id}/repositories/{repository_id}/builds",
    response_model=BuildAcceptedView,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def request_build(
    project_id: UUID,
    repository_id: UUID,
    body: BuildRequest,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> BuildAcceptedView:
    command = RequestBuildCommand(
        project_id=project_id,
        repository_id=repository_id,
        service_id=body.service_id,
        source_commit_sha=body.source_commit_sha,
        dockerfile_path=body.dockerfile_path,
        build_context=body.build_context,
        architecture=body.architecture,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: BuildAcceptedView.model_validate(value.model_dump()), raise_application_error
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/branches",
    response_model=list[BranchView],
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_branches(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> list[BranchView]:
    query = ListBranchesQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: [BranchView.model_validate(item.model_dump()) for item in value.items],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/source-revisions/resolve",
    response_model=SourceRevisionView,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def resolve_source_revision(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    ref: Annotated[str, Query(min_length=1, max_length=255)],
) -> SourceRevisionView:
    query = ResolveSourceRevisionQuery(project_id=project_id, repository_id=repository_id, ref=ref)
    result = await module.query(query)
    return result.on_match(
        lambda value: SourceRevisionView.model_validate(value.model_dump()), raise_application_error
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/pull-requests",
    response_model=list[PullRequestView],
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_pull_requests(
    project_id: UUID,
    repository_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
    state: Literal["open", "closed", "all"] = "open",
) -> list[PullRequestView]:
    query = ListPullRequestsQuery(project_id=project_id, repository_id=repository_id, state=state)
    result = await module.query(query)
    return result.on_match(
        lambda value: [PullRequestView.model_validate(item.model_dump()) for item in value.items],
        raise_application_error,
    )


@router.get(
    "/projects/{project_id}/repositories/{repository_id}/pull-requests/{pull_request_number}",
    response_model=PullRequestView,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_pull_request(
    project_id: UUID,
    repository_id: UUID,
    pull_request_number: int,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> PullRequestView:
    query = GetPullRequestQuery(
        project_id=project_id,
        repository_id=repository_id,
        pull_request_number=pull_request_number,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: PullRequestView.model_validate(value.model_dump()),
        raise_application_error,
    )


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
    module: FromDishka[HubFacade],
) -> list[WorkflowView]:
    query = ListWorkflowsQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [WorkflowView.model_validate(value.model_dump()) for value in result.items],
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
    module: FromDishka[HubFacade],
    workflow_id: Annotated[str | None, Query(max_length=20, pattern=r"^[0-9]+$")] = None,
) -> list[WorkflowRunView]:
    query = ListWorkflowRunsQuery(
        project_id=project_id,
        repository_id=repository_id,
        workflow_id=workflow_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            WorkflowRunView.model_validate(value.model_dump()) for value in result.items
        ],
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
    module: FromDishka[HubFacade],
) -> WorkflowRunView:
    query = GetWorkflowRunQuery(
        project_id=project_id,
        repository_id=repository_id,
        run_id=run_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: WorkflowRunView.model_validate(value.model_dump()), raise_application_error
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
    module: FromDishka[HubFacade],
) -> list[WorkflowLogView]:
    query = GetWorkflowLogsQuery(
        project_id=project_id,
        repository_id=repository_id,
        run_id=run_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            WorkflowLogView(name=log.name, content=log.content) for log in result.items
        ],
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
    module: FromDishka[HubFacade],
) -> WorkflowActionAccepted:
    command = TriggerWorkflowCommand(
        project_id=project_id,
        repository_id=repository_id,
        workflow_id=workflow_id,
        branch=body.branch,
        inputs=body.inputs,
    )
    result = await module.execute(command)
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
    module: FromDishka[HubFacade],
) -> WorkflowActionAccepted:
    command = RetryWorkflowCommand(
        project_id=project_id,
        repository_id=repository_id,
        run_id=run_id,
    )
    result = await module.execute(command)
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
    module: FromDishka[HubFacade],
) -> WorkflowActionAccepted:
    command = CancelWorkflowCommand(
        project_id=project_id,
        repository_id=repository_id,
        run_id=run_id,
    )
    result = await module.execute(command)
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
    module: FromDishka[HubFacade],
) -> list[DeploymentView]:
    query = ListProviderDeploymentsQuery(project_id=project_id, repository_id=repository_id)
    result = await module.query(query)
    return result.on_match(
        lambda result: [
            DeploymentView.model_validate(value.model_dump()) for value in result.items
        ],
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
    module: FromDishka[HubFacade],
) -> DeploymentView:
    query = GetProviderDeploymentQuery(
        project_id=project_id,
        repository_id=repository_id,
        deployment_id=deployment_id,
    )
    result = await module.query(query)
    return result.on_match(
        lambda value: DeploymentView.model_validate(value.model_dump()), raise_application_error
    )
