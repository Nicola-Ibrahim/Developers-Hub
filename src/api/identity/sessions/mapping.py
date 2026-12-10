"""API response mapping for authenticated Identity principals."""

from api.identity.authentication.schemas import BrowserPrincipalResponse
from identity.contracts import AuthenticatedPrincipal


def _principal(principal: AuthenticatedPrincipal) -> BrowserPrincipalResponse:
    return BrowserPrincipalResponse(
        user_id=principal.user_id,
        session_id=principal.session_id,
    )
