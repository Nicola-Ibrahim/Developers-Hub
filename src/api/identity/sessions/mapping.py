"""API response mapping for authenticated Identity principals."""

from api.identity.authentication.schemas import (
    BrowserMembershipResponse,
    BrowserPrincipalIdentityResponse,
    BrowserPrincipalResponse,
)
from identity.domain.records import SessionPrincipal


def _principal(principal: SessionPrincipal) -> BrowserPrincipalResponse:
    return BrowserPrincipalResponse(
        user_id=principal.user_id,
        user_name=principal.user_name,
        session_id=principal.session_id,
        project_id=principal.project_id,
        project_name=principal.project_name,
        role=principal.role,
        scopes=list(principal.scopes),
        csrf_token=principal.csrf_token,
        memberships=[
            BrowserMembershipResponse(
                project_id=member.project_id, project_name=member.project_name, role=member.role
            )
            for member in principal.memberships
        ],
    )


def _principal_identity(principal: SessionPrincipal) -> BrowserPrincipalIdentityResponse:
    return BrowserPrincipalIdentityResponse(
        user_id=principal.user_id,
        user_name=principal.user_name,
        session_id=principal.session_id,
        project_id=principal.project_id,
        project_name=principal.project_name,
        role=principal.role,
        scopes=list(principal.scopes),
        memberships=[
            BrowserMembershipResponse(
                project_id=member.project_id, project_name=member.project_name, role=member.role
            )
            for member in principal.memberships
        ],
    )
