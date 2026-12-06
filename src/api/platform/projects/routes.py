"""Project registration and metadata routes."""

from dataclasses import asdict
from typing import Annotated, Literal, cast
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends

from api.core.dependencies import ProjectAccess
from api.core.errors import error_responses, raise_application_error
from api.core.security.request_identity import (
    RequestIdentity,
    request_identity,
)
from api.identity.authentication.credentials import BrowserCredentials, require_cookie_session
from api.platform.projects.memberships import router as memberships_router
from api.platform.projects.schemas import ProjectUpdateBody, ProjectView
from hub.application.interfaces.module import PlatformModule
from hub.application.projects.get_project.query import (
    GetProject,
)
from hub.application.projects.list_projects.query import (
    ListProjects,
)
from hub.application.projects.update_project.command import UpdateProject
from hub.application.shared.dto import AccessContext
from hub.authorization import ALL_SCOPES
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.dispatch import IdentityModule

router = APIRouter()
Bearer = Annotated[RequestIdentity, Depends(request_identity)]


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
    access: ProjectAccess,
    module: FromDishka[PlatformModule],
) -> ProjectView:
    result = await module.execute(
        UpdateProject(access=access, project_id=project_id, name=body.name)
    )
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
    project_id: UUID, access: ProjectAccess, module: FromDishka[PlatformModule]
) -> ProjectView:
    message = GetProject(access=access, project_id=project_id)
    result = await module.query(message)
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
    credentials: Bearer,
    identity: FromDishka[IdentityModule],
    module: FromDishka[PlatformModule],
) -> list[ProjectView]:
    if isinstance(credentials, BrowserCredentials):
        session_result = await identity.query(
            AuthenticateSessionQuery(session_token=require_cookie_session(credentials))
        )
        principal = session_result.on_match(lambda value: value, raise_application_error)
        user_id = principal.user_id
        accesses = tuple(
            AccessContext(
                principal.user_id,
                member.project_id,
                cast(Literal["developer", "admin"], member.role),
                frozenset(ALL_SCOPES),
            )
            for member in principal.memberships
            if member.role in {"developer", "admin"}
        )
    else:
        token_result = await identity.query(AuthenticateApiTokenQuery(token=credentials))
        token_principal = token_result.on_match(lambda value: value, raise_application_error)
        user_id = token_principal.user_id
        accesses = (
            AccessContext(
                token_principal.user_id,
                token_principal.project_id,
                token_principal.role,
                token_principal.scopes,
            ),
        )
    message = ListProjects(user_id=user_id, accesses=accesses)
    result = await module.query(message)
    return result.on_match(
        lambda rows: [ProjectView.model_validate(asdict(row)) for row in rows],
        raise_application_error,
    )


router.include_router(memberships_router)
