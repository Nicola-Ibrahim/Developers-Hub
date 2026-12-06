"""Translate Identity authentication into shared trusted request facts."""

from typing import cast

from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.api_tokens.authenticate_api_token.result import AuthenticatedPrincipal
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.shared.errors import IdentityUnavailable
from identity.domain.errors import AuthenticationRejected
from identity.domain.records import SessionPrincipal
from identity.domain.session_errors import SessionAuthenticationRejected
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.authorization.interfaces import AuthenticationRequired, AuthorizationUnavailable
from shared.authorization.models import TrustedIdentity
from shared.mediator import Query
from shared.result import Result


class IdentityRequestAuthenticator:
    def __init__(self, identity: IdentityModule) -> None:
        self._identity = identity

    async def authenticate(self, credentials: RequestCredentials) -> TrustedIdentity:
        supplied = credentials.identity
        if isinstance(supplied, str):
            result: (
                Result[AuthenticatedPrincipal] | Result[SessionPrincipal]
            ) = await self._identity.query(AuthenticateApiTokenQuery(token=supplied))
        elif isinstance(supplied, SessionCredentials) and supplied.session_token is not None:
            result = await self._identity.query(
                cast(
                    Query[SessionPrincipal],
                    AuthenticateSessionQuery(
                        session_token=supplied.session_token,
                        project_id=supplied.project_id,
                        csrf_token=supplied.csrf_token if supplied.mutate else None,
                    ),
                )
            )
        else:
            raise AuthenticationRequired()
        if result.is_fail:
            error = result.failure.error
            if isinstance(error, (AuthenticationRejected, SessionAuthenticationRejected)):
                raise AuthenticationRequired() from error
            if isinstance(error, IdentityUnavailable):
                raise AuthorizationUnavailable("Identity authentication is unavailable") from error
            raise error
        principal = result.value
        return TrustedIdentity(
            principal.user_id,
            principal.project_id,
            principal.role,
            tuple(principal.scopes),
        )
