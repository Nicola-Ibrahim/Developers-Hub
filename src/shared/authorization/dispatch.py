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
    raise ValueError(
        f"No stable authorization action is configured for {request_type.__qualname__}"
    )


async def require_authorized(
    authorizer: AuthorizationDecisionPort,
    command_or_query: object,
    facts: AuthorizationRequest,
    denied: Exception | Callable[[str | None], Exception],
) -> AuthorizationDecision:
    decision = await authorizer.evaluate(
        replace(facts, action=authorization_action_for(command_or_query))
    )
    if not isinstance(decision, AuthorizationDecision) or type(decision.allowed) is not bool:
        raise AuthorizationUnavailable("Invalid authorization decision")
    if not decision.allowed:
        raise denied if isinstance(denied, Exception) else denied(decision.reason)
    return decision
