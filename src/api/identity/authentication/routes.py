"""Browser login, project selection and logout routes."""

from typing import Annotated

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Request, Response

from api.core.dependencies import BrowserIdentity
from api.core.errors import APIError, error_responses, raise_application_error
from api.identity.authentication.credentials import (
    CSRF_HEADER,
    SESSION_COOKIE,
    require_browser_origin,
    require_cookie_session,
)
from api.identity.authentication.login_rate_limit import login_request_rate_limiter
from api.identity.authentication.schemas import (
    BrowserSessionResponse,
    LoginRequest,
    LoginResponse,
    LogoutAllResponse,
    SelectProjectRequest,
)
from api.identity.sessions.mapping import _principal
from api.settings.config import BrowserCookiePolicy
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.logout.command import LogoutCommand
from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.application.sessions.select_active_project.command import (
    SelectActiveProjectCommand,
)
from identity.contracts import IdentityFacade

standalone_router = APIRouter()
router = APIRouter()


@standalone_router.post(
    "/auth/login", tags=["identity"], responses=error_responses(401, 422, 429, 503)
)
@inject
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    module: FromDishka[IdentityFacade],
    cookie_policy: FromDishka[BrowserCookiePolicy],
) -> LoginResponse:
    require_browser_origin(request, cookie_policy.allowed_origins)
    peer = request.client.host if request.client is not None else None
    with login_request_rate_limiter.admit(peer) as allowed:
        if not allowed:
            raise APIError(429, "login_rate_limited", "Too many login requests. Try again later.")
        command = LoginCommand(
            user_name=body.user_name, password=body.password, project_id=body.project_id
        )
        result = await module.execute(command)

    view, session = result.on_match(
        lambda value: (
            LoginResponse(
                csrf_token=value.csrf_token,
                principal=_principal(value.principal),
                absolute_expires_at=value.absolute_expires_at,
            ),
            value,
        ),
        raise_application_error,
    )
    response.set_cookie(
        SESSION_COOKIE,
        session.session_token,
        httponly=True,
        secure=cookie_policy.secure,
        samesite="lax",
        path="/api/v1",
        max_age=8 * 60 * 60,
    )
    response.headers["Cache-Control"] = "no-store"
    return view


@router.post("/auth/project", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503))
@inject
async def select_project(
    body: SelectProjectRequest,
    credentials: BrowserIdentity,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityFacade],
) -> BrowserSessionResponse:
    command = SelectActiveProjectCommand(
        project_id=body.project_id,
    )
    result = await module.execute(command)
    selected = result.on_match(lambda value: value, raise_application_error)
    principal_result = await module.query(
        AuthenticateSessionQuery(
            session_token=require_cookie_session(credentials),
            project_id=body.project_id,
        )
    )
    principal = principal_result.on_match(lambda value: value, raise_application_error)
    return BrowserSessionResponse(
        csrf_token=selected.csrf_token,
        principal=_principal(principal),
    )


@router.post(
    "/auth/logout",
    status_code=204,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 422, 503),
)
@inject
async def logout(
    credentials: BrowserIdentity,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    response: Response,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    module: FromDishka[IdentityFacade],
) -> Response:
    command = LogoutCommand()
    result = await module.execute(command)

    result.on_match(lambda _: None, raise_application_error)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/api/v1",
        secure=cookie_policy.secure,
        httponly=True,
        samesite="lax",
    )
    response.status_code = 204
    return response


@router.post(
    "/auth/logout-all", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503)
)
@inject
async def logout_all(
    _credentials: BrowserIdentity,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    response: Response,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    module: FromDishka[IdentityFacade],
) -> LogoutAllResponse:
    command = RevokeAllSessionsCommand()
    result = await module.execute(command)

    view = result.on_match(
        lambda outcome: LogoutAllResponse(revoked=outcome.count), raise_application_error
    )
    response.delete_cookie(
        SESSION_COOKIE,
        path="/api/v1",
        secure=cookie_policy.secure,
        httponly=True,
        samesite="lax",
    )
    return view
