"""Current-session, session-list and password routes."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Query, Response

from api.core.dependencies import BrowserIdentity
from api.core.errors import error_responses, raise_application_error
from api.core.pagination import (
    DEFAULT_PAGE_SIZE,
    PageLimit,
    decode_cursor,
    encode_cursor,
    parse_cursor_timestamp,
)
from api.identity.authentication.credentials import (
    CSRF_HEADER,
    SESSION_COOKIE,
    require_cookie_session,
)
from api.identity.authentication.schemas import BrowserIdentityResponse, BrowserSessionResponse
from api.identity.sessions.mapping import _principal, _principal_identity
from api.identity.sessions.schemas import (
    ChangePasswordRequest,
    SessionPageResponse,
    SessionResponse,
)
from api.settings.config import BrowserCookiePolicy
from identity.application.accounts.change_password.command import ChangePasswordCommand
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.sessions.list_sessions.query import ListSessionsQuery
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.application.sessions.rotate_csrf.command import RotateCsrfCommand
from identity.contracts import IdentityFacade

router = APIRouter()


@router.get("/me/browser", tags=["identity"], responses=error_responses(400, 401, 403, 503))
@inject
async def browser_me(
    credentials: BrowserIdentity,
    response: Response,
    module: FromDishka[IdentityFacade],
) -> BrowserIdentityResponse:
    query = AuthenticateSessionQuery(
        session_token=require_cookie_session(credentials),
        project_id=credentials.project_id,
    )
    result = await module.query(query)

    view = result.on_match(
        lambda principal: BrowserIdentityResponse(principal=_principal_identity(principal)),
        raise_application_error,
    )
    response.headers["Cache-Control"] = "no-store"
    return view


@router.post(
    "/me/browser/csrf",
    tags=["identity"],
    responses=error_responses(400, 401, 403, 503),
)
@inject
async def rotate_browser_csrf(
    credentials: BrowserIdentity,
    response: Response,
    module: FromDishka[IdentityFacade],
) -> BrowserSessionResponse:
    command = RotateCsrfCommand()
    result = await module.execute(command)
    rotated = result.on_match(lambda value: value, raise_application_error)
    principal_result = await module.query(
        AuthenticateSessionQuery(
            session_token=require_cookie_session(credentials),
            project_id=credentials.project_id,
        )
    )
    principal = principal_result.on_match(lambda value: value, raise_application_error)
    view = BrowserSessionResponse(
        csrf_token=rotated.csrf_token,
        principal=_principal(principal),
    )
    response.headers["Cache-Control"] = "no-store"
    return view


@router.get("/me/sessions", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503))
@inject
async def sessions(
    _credentials: BrowserIdentity,
    response: Response,
    module: FromDishka[IdentityFacade],
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query()] = None,
    current: Annotated[bool | None, Query()] = None,
) -> SessionPageResponse:
    response.headers["Cache-Control"] = "no-store"
    query = ListSessionsQuery(
        limit=limit + 1,
        before=decode_cursor(cursor, parse_cursor_timestamp, UUID),
        current=current,
    )
    result = await module.query(query)
    values = result.on_match(lambda rows: rows, raise_application_error)
    last = values[limit - 1] if len(values) > limit else None
    return SessionPageResponse(
        items=[
            SessionResponse(
                session_id=item.session_id,
                created_at=item.created_at,
                last_seen_at=item.last_seen_at,
                idle_expires_at=item.idle_expires_at,
                absolute_expires_at=item.absolute_expires_at,
                current=item.current,
            )
            for item in values[:limit]
        ],
        next_cursor=encode_cursor(last.created_at.isoformat(), str(last.session_id))
        if last
        else None,
    )


@router.delete(
    "/me/sessions/{session_id}",
    status_code=204,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 422, 503),
)
@inject
async def revoke_session(
    session_id: UUID,
    _credentials: BrowserIdentity,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    response: Response,
    module: FromDishka[IdentityFacade],
) -> Response:
    command = RevokeSessionCommand(
        session_id=session_id,
    )
    result = await module.execute(command)

    result.on_match(lambda _: None, raise_application_error)
    response.status_code = 204
    return response


@router.post(
    "/me/password",
    status_code=204,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 422, 503),
)
@inject
async def change_password(
    body: ChangePasswordRequest,
    _credentials: BrowserIdentity,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    response: Response,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    module: FromDishka[IdentityFacade],
) -> Response:
    command = ChangePasswordCommand(
        current_password=body.current_password,
        new_password=body.new_password,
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
