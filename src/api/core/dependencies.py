"""HTTP dependencies for browser credentials and project path consistency."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import inject
from fastapi import Depends, Request

from api.core.errors import APIError
from api.core.security.request_identity import (
    RequestIdentity,
    authenticated_identity,
    browser_request_identity,
    request_identity,
)
from api.identity.authentication.credentials import PROJECT_HEADER, BrowserCredentials
from identity.domain.records import SessionPrincipal

BrowserIdentity = Annotated[BrowserCredentials, Depends(browser_request_identity)]
IdentityPrincipal = Annotated[SessionPrincipal, Depends(authenticated_identity)]
Credentials = Annotated[RequestIdentity, Depends(request_identity)]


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
