"""Common enforcement used by the existing application dispatch boundaries."""

from collections.abc import Callable
from dataclasses import replace

from shared.authorization.interfaces import AuthorizationDecisionPort, AuthorizationUnavailable
from shared.authorization.models import AuthorizationDecision, AuthorizationRequest


def operation_id(message: object) -> str:
    message_type = message if isinstance(message, type) else type(message)
    configured = getattr(message_type, "authorization_action", None)
    if isinstance(configured, str) and configured:
        return configured
    actions = {
        "GetProject": "projects.get",
        "ListProjects": "projects.list",
        "ListProjectMembers": "projects.members.list",
        "ManageProjectMembership": "projects.members.manage",
        "UpdateProject": "projects.update",
        "CreateProject": "projects.create",
        "ListCatalog": "resources.catalog.list",
        "ListResources": "resources.list",
        "GetResource": "resources.get",
        "GetOperation": "resources.operations.get",
        "ListResourceActivity": "resources.activity.list",
        "GetDatabaseConnection": "resources.database.connection.get",
        "RequestTemporaryDatabase": "resources.database.request",
        "DeleteDatabase": "resources.database.delete",
        "RenewDatabase": "resources.lease.renew",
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
        return actions[message_type.__name__]
    except KeyError:
        raise ValueError(
            f"No stable authorization action is configured for {message_type.__name__}"
        ) from None


async def require_authorized(
    authorizer: AuthorizationDecisionPort,
    message: object,
    facts: AuthorizationRequest,
    denied: Exception | Callable[[str | None], Exception],
) -> None:
    decision = await authorizer.evaluate(replace(facts, action=operation_id(message)))
    if not isinstance(decision, AuthorizationDecision) or type(decision.allowed) is not bool:
        raise AuthorizationUnavailable("Invalid authorization decision")
    if not decision.allowed:
        raise denied if isinstance(denied, Exception) else denied(decision.reason)
