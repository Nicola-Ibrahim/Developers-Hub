"""API response mapping for authenticated Identity principals."""

from api.identity.authentication.schemas import BrowserPrincipalResponse
from identity.domain.records import SessionPrincipal


def _principal(principal: SessionPrincipal) -> BrowserPrincipalResponse:
    return BrowserPrincipalResponse(
        user_id=principal.user_id,
        session_id=principal.session_id,
    )
