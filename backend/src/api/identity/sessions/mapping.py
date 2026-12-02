"""API response mapping for authenticated Identity principals."""

from api.identity.authentication.schemas import BrowserMembershipView, BrowserPrincipalView
from identity.domain.records import SessionPrincipal


def _principal(principal: SessionPrincipal) -> BrowserPrincipalView:
    return BrowserPrincipalView(
        userId=principal.user_id,
        userName=principal.user_name,
        sessionId=principal.session_id,
        projectId=principal.project_id,
        projectName=principal.project_name,
        role=principal.role,
        scopes=list(principal.scopes),
        csrfToken=principal.csrf_token,
        memberships=[
            BrowserMembershipView(
                projectId=member.project_id, projectName=member.project_name, role=member.role
            )
            for member in principal.memberships
        ],
    )
