"""Project metadata routes."""

from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter

from api.core.dependencies import Credentials, ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.hub.projects.memberships import router as memberships_router
from api.hub.projects.schemas import (
    EnvironmentPolicyBody,
    EnvironmentPolicyView,
    ProjectUpdateBody,
    ProjectView,
)
from hub.application.projects.get_project import GetProjectQuery
from hub.application.projects.list_projects import ListProjectsQuery
from hub.application.projects.update_environment_policy import UpdateEnvironmentPolicyCommand
from hub.application.projects.update_project import UpdateProjectCommand
from hub.contracts import HubFacade

router = APIRouter()


@router.put(
    "/projects/{project_id}/environments/{environment_id}/policy",
    response_model=EnvironmentPolicyView,
    responses=error_responses(400, 401, 403, 404, 422, 503),
    tags=["projects"],
)
@inject
async def update_environment_policy(
    project_id: UUID,
    environment_id: UUID,
    body: EnvironmentPolicyBody,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> EnvironmentPolicyView:
    command = UpdateEnvironmentPolicyCommand(
        project_id=project_id,
        environment_id=environment_id,
        maximum_lifetime_seconds=body.maximum_lifetime_seconds,
    )
    result = await module.execute(command)
    return result.on_match(
        lambda value: EnvironmentPolicyView.model_validate(value.model_dump()),
        raise_application_error,
    )


@router.put(
    "/projects/{project_id}",
    response_model=ProjectView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["projects"],
)
@inject
async def update_project(
    project_id: UUID,
    body: ProjectUpdateBody,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ProjectView:
    command = UpdateProjectCommand(project_id=project_id, name=body.name)
    result = await module.execute(command)
    return result.on_match(
        lambda value: ProjectView.model_validate(value.model_dump()), raise_application_error
    )


@router.get(
    "/projects/{project_id}",
    response_model=ProjectView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["projects"],
)
@inject
async def project(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ProjectView:
    query = GetProjectQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: ProjectView.model_validate(value.model_dump()), raise_application_error
    )


@router.get(
    "/projects",
    response_model=list[ProjectView],
    responses=error_responses(400, 401, 403, 503),
    tags=["projects"],
)
@inject
async def projects(
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> list[ProjectView]:
    query = ListProjectsQuery()
    result = await module.query(query)
    return result.on_match(
        lambda result: [ProjectView.model_validate(row.model_dump()) for row in result.items],
        raise_application_error,
    )


router.include_router(memberships_router)
