"""Private per-request credentials; never included in responses or logs."""

from typing import Annotated

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends, Request

from api.core.errors import raise_application_error
from api.identity.authentication.credentials import (
    BrowserCredentials,
    browser_credentials,
    require_browser_mutation,
    require_browser_origin,
    require_cookie_session,
)
from api.settings.config import BrowserCookiePolicy
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.contracts import IdentityFacade
from identity.domain.records import SessionPrincipal
from shared.authorization.credentials import RequestCredentials

type RequestIdentity = BrowserCredentials


@inject
async def request_identity(
    request: Request,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    request_credentials: FromDishka[RequestCredentials],
) -> RequestIdentity:
    browser = browser_credentials(request)
    if browser.mutate:
        require_browser_mutation(request, cookie_policy.allowed_origins)
    request_credentials.identity = browser
    return browser


@inject
async def browser_request_identity(
    request: Request,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    request_credentials: FromDishka[RequestCredentials],
) -> BrowserCredentials:
    """Cookie-only authentication for browser routes with no bearer security scheme."""
    credentials = browser_credentials(request)
    require_cookie_session(credentials)
    if credentials.mutate:
        require_browser_origin(request, cookie_policy.allowed_origins)
    request_credentials.identity = credentials
    return credentials


@inject
async def authenticated_identity(
    module: FromDishka[IdentityFacade],
    credentials: Annotated[BrowserCredentials, Depends(browser_request_identity)],
) -> SessionPrincipal:
    query = AuthenticateSessionQuery(
        session_token=require_cookie_session(credentials), project_id=credentials.project_id
    )
    result = await module.query(query)
    return result.on_match(lambda value: value, raise_application_error)
