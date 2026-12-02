"""Browser login, project selection and logout routes."""

from typing import Annotated

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Request, Response

from api.core.errors import APIError, error_responses, raise_application_error
from api.identity.authentication.credentials import (
    CSRF_HEADER,
    SESSION_COOKIE,
    browser_credentials,
    require_browser_origin,
    require_cookie_session,
)
from api.identity.authentication.login_rate_limit import login_request_rate_limiter
from api.identity.authentication.schemas import (
    BrowserSessionView,
    LoginBody,
    LoginView,
    LogoutAllView,
    ProjectBody,
)
from api.identity.sessions.mapping import _principal
from api.settings.config import BrowserCookiePolicy
from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.logout.command import LogoutCommand
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.application.sessions.select_active_project.command import (
    SelectActiveProjectCommand,
)

standalone_router = APIRouter()
router = APIRouter()


@standalone_router.post(
    "/auth/login", tags=["identity"], responses=error_responses(401, 422, 429, 503)
)
@inject
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    module: FromDishka[IdentityModule],
    cookie_policy: FromDishka[BrowserCookiePolicy],
) -> LoginView:
    require_browser_origin(request, cookie_policy.allowed_origins)
    peer = request.client.host if request.client is not None else None
    with login_request_rate_limiter.admit(peer) as allowed:
        if not allowed:
            raise APIError(429, "login_rate_limited", "Too many login requests. Try again later.")
        result = await module.execute(
            LoginCommand(
                user_name=body.user_name, password=body.password, project_id=body.project_id
            )
        )

    view, session = result.on_match(
        lambda value: (
            LoginView(
                csrfToken=value.csrf_token,
                principal=_principal(value.principal),
                absoluteExpiresAt=value.absolute_expires_at.isoformat(),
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
    body: ProjectBody,
    request: Request,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> BrowserSessionView:
    command = SelectActiveProjectCommand(
        session_token=require_cookie_session(browser_credentials(request)),
        project_id=body.project_id,
    )
    result = await module.execute(command)

    return result.on_match(
        lambda principal: BrowserSessionView(
            csrfToken=principal.csrf_token, principal=_principal(principal)
        ),
        raise_application_error,
    )


@router.post(
    "/auth/logout",
    status_code=204,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 422, 503),
)
@inject
async def logout(
    request: Request,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    response: Response,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    module: FromDishka[IdentityModule],
) -> Response:
    command = LogoutCommand(
        session_token=require_cookie_session(browser_credentials(request)),
    )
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
    request: Request,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    response: Response,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    module: FromDishka[IdentityModule],
) -> LogoutAllView:
    command = RevokeAllSessionsCommand(actor_id=request.state.identity_principal.user_id)
    result = await module.execute(command)

    view = result.on_match(lambda count: LogoutAllView(revoked=count), raise_application_error)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/api/v1",
        secure=cookie_policy.secure,
        httponly=True,
        samesite="lax",
    )
    return view
