"""Project membership administration endpoints."""

from datetime import UTC, datetime
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Response

from api.core.dependencies import ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.platform.projects.schemas import MembershipBody, ProjectMemberView
from hub.application.interfaces.module import PlatformModule
from hub.application.projects.list_project_members.query import ListProjectMembersQuery
from hub.application.projects.manage_project_membership.command import (
    ManageProjectMembershipCommand,
)

router = APIRouter()


@router.get(
    "/projects/{project_id}/members",
    response_model=list[ProjectMemberView],
    responses=error_responses(400, 401, 403, 404, 422, 503),
    tags=["identity"],
)
@inject
async def list_project_members(
    project_id: UUID,
    _credentials: ProjectCredentials,
    response: Response,
    module: FromDishka[PlatformModule],
) -> list[ProjectMemberView]:
    response.headers["Cache-Control"] = "no-store"
    query = ListProjectMembersQuery(project_id=project_id)
    result = await module.query(query)
    members = result.on_match(lambda value: value, raise_application_error)
    return [
        ProjectMemberView(user_id=user_id, user_name=name, role=role, active=active)
        for user_id, name, role, active in members
    ]


@router.put(
    "/projects/{project_id}/members/{user_id}",
    status_code=204,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["identity"],
)
@inject
async def set_project_member(
    project_id: UUID,
    user_id: UUID,
    body: MembershipBody,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> Response:
    command = ManageProjectMembershipCommand(
        project_id=project_id,
        user_id=user_id,
        role=body.role,
        now=datetime.now(UTC),
    )
    result = await module.execute(command)
    result.on_match(lambda value: value, raise_application_error)
    return Response(status_code=204)


@router.delete(
    "/projects/{project_id}/members/{user_id}",
    status_code=204,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["identity"],
)
@inject
async def remove_project_member(
    project_id: UUID,
    user_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[PlatformModule],
) -> Response:
    command = ManageProjectMembershipCommand(
        project_id=project_id,
        user_id=user_id,
        role=None,
        now=datetime.now(UTC),
    )
    result = await module.execute(command)
    result.on_match(lambda value: value, raise_application_error)
    return Response(status_code=204)
