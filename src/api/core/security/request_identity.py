"""Private per-request credentials; never included in responses or logs."""

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Request

from api.identity.authentication.credentials import (
    BrowserCredentials,
    browser_credentials,
    require_browser_mutation,
    require_browser_origin,
    require_cookie_session,
)
from api.settings.config import BrowserCookiePolicy
from shared.authorization.credentials import RequestCredentials

type RequestIdentity = BrowserCredentials


@inject
async def request_identity(
    request: Request,
    cookie_policy: FromDishka[BrowserCookiePolicy],
    request_credentials: FromDishka[RequestCredentials],
) -> RequestIdentity:
    browser = browser_credentials(request)
    if browser.csrf_required:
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
    if credentials.csrf_required:
        require_browser_origin(request, cookie_policy.allowed_origins)
    request_credentials.identity = credentials
    return credentials
