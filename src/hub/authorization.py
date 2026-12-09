"""Build OPA input from identifiers and authorization facts trusted by the Module."""

from uuid import UUID

from shared.authorization.interfaces import AuthorizationDenied
from shared.authorization.models import AuthorizationRequest


def authorization_facts(
    command_or_query: object,
    *,
    actor_id: UUID,
    project_id: UUID | None,
    role: str | None,
    owner_id: UUID | None = None,
    target_exists: bool | None = None,
    repository_role: str | None = None,
) -> AuthorizationRequest:
    """Form the policy request without adding wrappers to commands or queries."""
    kind = getattr(command_or_query, "authorization_resource", None)
    if not isinstance(kind, str) or not kind:
        raise AuthorizationDenied()
    resource_id = next(
        (
            getattr(command_or_query, key)
            for key in (
                "repository_id",
                "connector_id",
                "resource_id",
                "operation_id",
                "workflow_run_id",
                "deployment_id",
                "project_id",
            )
            if isinstance(getattr(command_or_query, key, None), UUID)
        ),
        None,
    )
    return AuthorizationRequest(
        subject_id=actor_id,
        action=getattr(command_or_query, "authorization_action", ""),
        resource_kind=kind,
        resource_id=resource_id,
        project_id=project_id,
        role=role,
        owner_id=owner_id,
        target_exists=target_exists,
        repository_role=repository_role,
    )
