"""HTTP authentication/access mapping; DI supplies ready application capabilities."""

from typing import Annotated, Literal, cast

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends

from api.core.errors import APIError, raise_application_error
from api.core.security.request_identity import (
    RequestIdentity,
    request_identity,
)
from api.identity.authentication.credentials import BrowserCredentials, require_cookie_session
from api.identity.principal.schemas import PrincipalView
from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.shared.errors import PlatformRequestError
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.dispatch import IdentityModule


@inject
async def current_principal(
    credentials: Annotated[RequestIdentity, Depends(request_identity)],
    identity: FromDishka[IdentityModule],
) -> PrincipalView:
    if isinstance(credentials, BrowserCredentials):
        session_token = require_cookie_session(credentials)
        csrf_token = credentials.csrf_token if credentials.mutate else None
        if credentials.mutate and csrf_token is None:
            raise APIError(
                401, "authentication_rejected", "Credentials or browser session are invalid"
            )
        principal = (
            await identity.query(
                AuthenticateSessionQuery(
                    session_token=session_token,
                    project_id=credentials.project_id,
                    csrf_token=csrf_token,
                )
            )
        ).on_match(lambda value: value, raise_application_error)
        if principal.project_id is None or principal.role not in {"developer", "admin"}:
            raise PlatformRequestError("project_required", "Select an authorized project", 409)
        return PrincipalView(
            user_id=principal.user_id,
            project_id=principal.project_id,
            role=cast(Literal["developer", "admin"], principal.role),
            scopes=list(principal.scopes),
        )
    token_principal = (await identity.query(AuthenticateApiTokenQuery(token=credentials))).on_match(
        lambda value: value, raise_application_error
    )
    return PrincipalView(
        user_id=token_principal.user_id,
        project_id=token_principal.project_id,
        role=token_principal.role,
        scopes=sorted(token_principal.scopes),
    )


async def platform_access(
    principal: Annotated[PrincipalView, Depends(current_principal)],
) -> AccessContext:
    return AccessContext(
        principal.user_id, principal.project_id, principal.role, frozenset(principal.scopes)
    )
