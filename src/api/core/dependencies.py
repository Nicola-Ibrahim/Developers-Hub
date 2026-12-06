"""HTTP authentication/access mapping; DI supplies ready application capabilities."""

from typing import Annotated, Literal, cast
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends, Request

from api.core.errors import APIError, raise_application_error
from api.core.security.request_identity import (
    RequestIdentity,
    authenticated_identity,
    browser_request_identity,
    request_identity,
)
from api.identity.authentication.credentials import (
    PROJECT_HEADER,
    BrowserCredentials,
    require_cookie_session,
)
from api.identity.principal.schemas import PrincipalView
from hub.application.shared.errors import PlatformRequestError
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.dispatch import IdentityModule
from identity.domain.records import SessionPrincipal

BrowserIdentity = Annotated[BrowserCredentials, Depends(browser_request_identity)]
IdentityPrincipal = Annotated[SessionPrincipal, Depends(authenticated_identity)]
Credentials = Annotated[RequestIdentity, Depends(request_identity)]


async def _authenticate_browser(
    credentials: BrowserCredentials, identity: IdentityModule, project_id: UUID | None
) -> SessionPrincipal:
    session_token = require_cookie_session(credentials)
    csrf_token = credentials.csrf_token if credentials.mutate else None
    if credentials.mutate and csrf_token is None:
        raise APIError(401, "authentication_rejected", "Credentials or browser session are invalid")
    query = AuthenticateSessionQuery(
        session_token=session_token, project_id=project_id, csrf_token=csrf_token
    )
    result = await identity.query(query)
    return result.on_match(lambda value: value, raise_application_error)


async def _authenticate_project_principal(
    credentials: RequestIdentity, identity: IdentityModule, project_id: UUID | None = None
) -> PrincipalView:
    if isinstance(credentials, BrowserCredentials):
        principal = await _authenticate_browser(
            credentials, identity, project_id if project_id is not None else credentials.project_id
        )
        if principal.project_id is None or principal.role not in {"developer", "admin"}:
            raise PlatformRequestError("project_required", "Select an authorized project", 409)
        if project_id is not None and principal.project_id != project_id:
            raise APIError(
                403, "project_scope_mismatch", "Access is not permitted for this project"
            )
        return PrincipalView(
            user_id=principal.user_id,
            project_id=principal.project_id,
            role=cast(Literal["developer", "admin"], principal.role),
            scopes=list(principal.scopes),
        )
    query = AuthenticateApiTokenQuery(token=credentials)
    token_principal = (await identity.query(query)).on_match(
        lambda value: value, raise_application_error
    )
    if project_id is not None and token_principal.project_id != project_id:
        raise APIError(403, "project_scope_mismatch", "Access is not permitted for this project")
    return PrincipalView(
        user_id=token_principal.user_id,
        project_id=token_principal.project_id,
        role=token_principal.role,
        scopes=sorted(token_principal.scopes),
    )


@inject
async def current_principal(
    credentials: Credentials, identity: FromDishka[IdentityModule]
) -> PrincipalView:
    return await _authenticate_project_principal(credentials, identity)


def validate_project_header(request: Request, project_id: UUID) -> None:
    header = request.headers.get(PROJECT_HEADER)
    if not header:
        return
    try:
        legacy_id = UUID(header)
    except ValueError:
        raise APIError(400, "invalid_project", "Project header must be a UUID") from None
    if legacy_id != project_id:
        raise APIError(
            400, "project_context_conflict", "Project header conflicts with request path"
        )


@inject
async def project_credentials(
    project_id: UUID,
    request: Request,
    credentials: Credentials,
) -> RequestIdentity:
    validate_project_header(request, project_id)
    return credentials


ProjectCredentials = Annotated[RequestIdentity, Depends(project_credentials)]
TargetCredentials = Credentials
