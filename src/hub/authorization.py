"""Build OPA input from identifiers and authorization facts trusted by the Module."""

from typing import Any
from uuid import UUID

from shared.authorization.interfaces import AuthorizationDenied
from shared.authorization.models import AuthorizationRequest
from shared.mediator.messages import Command, Query


def authorization_facts(
    command_or_query: Command[Any] | Query[Any],
    *,
    actor_id: UUID,
    project_id: UUID | None,
    role: str | None,
    owner_id: UUID | None = None,
    target_exists: bool | None = None,
    repository_role: str | None = None,
) -> AuthorizationRequest:
    """Form the policy request without adding wrappers to commands or queries."""
    kind = command_or_query.authorization.resource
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
                "preparation_id",
                "run_id",
                "terraform_run_id",
                "stack_id",
                "connection_id",
                "server_id",
                "invitation_id",
                "instance_id",
                "project_id",
            )
            if isinstance(getattr(command_or_query, key, None), UUID)
        ),
        None,
    )
    return AuthorizationRequest(
        subject_id=actor_id,
        action=command_or_query.authorization.action or "",
        resource_kind=kind,
        resource_id=resource_id,
        project_id=project_id,
        role=role,
        owner_id=owner_id,
        target_exists=target_exists,
        repository_role=repository_role,
    )
