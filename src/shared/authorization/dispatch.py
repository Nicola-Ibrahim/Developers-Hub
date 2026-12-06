"""Common enforcement used by the existing application dispatch boundaries."""

from collections.abc import Callable
from dataclasses import replace

from shared.authorization.interfaces import AuthorizationDecisionPort, AuthorizationUnavailable
from shared.authorization.models import AuthorizationDecision, AuthorizationRequest


def authorization_action_for(command_or_query: object) -> str:
    request_type = (
        command_or_query if isinstance(command_or_query, type) else type(command_or_query)
    )
    configured = getattr(request_type, "authorization_action", None)
    if isinstance(configured, str) and configured:
        return configured
    actions = {
        "GetProjectQuery": "projects.get",
        "ListProjectsQuery": "projects.list",
        "ListProjectMembersQuery": "projects.members.list",
        "ManageProjectMembershipCommand": "projects.members.manage",
        "UpdateProjectCommand": "projects.update",
        "CreateProjectCommand": "projects.create",
        "ListCatalogQuery": "resources.catalog.list",
        "ListResourcesQuery": "resources.list",
        "GetResourceQuery": "resources.get",
        "GetOperationQuery": "resources.operations.get",
        "ListResourceActivityQuery": "resources.activity.list",
        "GetDatabaseConnectionQuery": "resources.database.connection.get",
        "RequestTemporaryDatabaseCommand": "resources.database.request",
        "DeleteDatabaseCommand": "resources.database.delete",
        "RenewDatabaseCommand": "resources.lease.renew",
        "ListSessionsQuery": "identity.sessions.list",
        "ProfileQuery": "identity.profile.get",
        "SecurityHistoryQuery": "identity.security_history.list",
        "RotateCsrfCommand": "identity.csrf.rotate",
        "LogoutCommand": "identity.sessions.logout",
        "RevokeAllSessionsCommand": "identity.sessions.revoke_all",
        "RevokeSessionCommand": "identity.sessions.revoke",
        "ChangePasswordCommand": "identity.password.change",
        "UpdateProfileCommand": "identity.profile.update",
        "ListPersonalTokensQuery": "identity.tokens.list",
        "CreatePersonalTokenCommand": "identity.tokens.create",
        "RotatePersonalTokenCommand": "identity.tokens.rotate",
        "RevokePersonalTokenCommand": "identity.tokens.revoke",
        "SelectActiveProjectCommand": "identity.projects.select_active",
    }
    try:
        return actions[request_type.__name__]
    except KeyError:
        raise ValueError(
            f"No stable authorization action is configured for {request_type.__name__}"
        ) from None


async def require_authorized(
    authorizer: AuthorizationDecisionPort,
    command_or_query: object,
    facts: AuthorizationRequest,
    denied: Exception | Callable[[str | None], Exception],
) -> None:
    decision = await authorizer.evaluate(
        replace(facts, action=authorization_action_for(command_or_query))
    )
    if not isinstance(decision, AuthorizationDecision) or type(decision.allowed) is not bool:
        raise AuthorizationUnavailable("Invalid authorization decision")
    if not decision.allowed:
        raise denied if isinstance(denied, Exception) else denied(decision.reason)
