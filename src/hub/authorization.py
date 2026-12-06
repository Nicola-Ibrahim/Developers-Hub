"""Build OPA input from identifiers and authorization facts trusted by the Module."""

from uuid import UUID

from shared.authorization.models import AuthorizationRequest

ALL_SCOPES = ("catalog:read", "resources:read", "resources:write", "connections:read")


def authorization_facts(
    message: object,
    *,
    actor_id: UUID,
    project_id: UUID | None,
    role: str | None,
    scopes: tuple[str, ...],
    owner_id: UUID | None = None,
    target_exists: bool | None = None,
    repository_role: str | None = None,
) -> AuthorizationRequest:
    """Form the policy request without adding an authorization wrapper to messages."""
    kind = getattr(message, "authorization_resource", None)
    if kind is None:
        module = type(message).__module__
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
            getattr(message, key)
            for key in ("repository_id", "resource_id", "operation_id", "project_id")
            if isinstance(getattr(message, key, None), UUID)
        ),
        None,
    )
    return AuthorizationRequest(
        subject_id=actor_id,
        action=getattr(message, "authorization_action", ""),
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
