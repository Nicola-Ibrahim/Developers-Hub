"""Project metadata routes."""

from dataclasses import asdict
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter

from api.core.dependencies import Credentials, ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.platform.projects.memberships import router as memberships_router
from api.platform.projects.schemas import ProjectUpdateBody, ProjectView
from hub.application.interfaces.module import PlatformModule
from hub.application.projects.get_project.query import GetProjectQuery
from hub.application.projects.list_projects.query import ListProjectsQuery
from hub.application.projects.update_project.command import UpdateProjectCommand

router = APIRouter()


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
    module: FromDishka[PlatformModule],
) -> ProjectView:
    command = UpdateProjectCommand(project_id=project_id, name=body.name)
    result = await module.execute(command)
    return result.on_match(
        lambda value: ProjectView.model_validate(asdict(value)), raise_application_error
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
    module: FromDishka[PlatformModule],
) -> ProjectView:
    query = GetProjectQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda value: ProjectView.model_validate(asdict(value)), raise_application_error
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
    module: FromDishka[PlatformModule],
) -> list[ProjectView]:
    query = ListProjectsQuery()
    result = await module.query(query)
    return result.on_match(
        lambda rows: [ProjectView.model_validate(asdict(row)) for row in rows],
        raise_application_error,
    )


router.include_router(memberships_router)
