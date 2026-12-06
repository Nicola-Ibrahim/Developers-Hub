"""Build OPA input from identifiers and authorization facts trusted by the Module."""

from uuid import UUID

from shared.authorization.models import AuthorizationRequest

ALL_SCOPES = ("catalog:read", "resources:read", "resources:write", "connections:read")


def authorization_facts(
    command_or_query: object,
    *,
    actor_id: UUID,
    project_id: UUID | None,
    role: str | None,
    scopes: tuple[str, ...],
    owner_id: UUID | None = None,
    target_exists: bool | None = None,
    repository_role: str | None = None,
) -> AuthorizationRequest:
    """Form the policy request without adding wrappers to commands or queries."""
    kind = getattr(command_or_query, "authorization_resource", None)
    if kind is None:
        module = type(command_or_query).__module__
        kind = (
            "integrations"
            if ".integrations." in module
            else "delivery"
            if ".delivery." in module
            else "projects"
            if ".projects." in module
            else "resources"
        )
    resource_id = next(
        (
            getattr(command_or_query, key)
            for key in ("repository_id", "resource_id", "operation_id", "project_id")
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
        subject_project_id=project_id,
        role=role,
        scopes=scopes,
        owner_id=owner_id,
        target_exists=target_exists,
        repository_role=repository_role,
    )
