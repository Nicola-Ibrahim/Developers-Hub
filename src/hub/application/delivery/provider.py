"""Shared mapping and connector authorization for external delivery calls."""

import re
from datetime import datetime
from uuid import UUID

from hub.application.interfaces.delivery import (
    DeploymentProjection,
    WorkflowProjection,
    WorkflowRunProjection,
    WorkflowRunStatus,
)
from hub.application.interfaces.integrations import (
    IntegrationRepository,
    RepositoryProviderAccess,
)
from hub.application.shared.errors import HubApplicationError


async def connector_for(
    integrations: IntegrationRepository,
    project_id: UUID,
    repository_id: UUID,
) -> RepositoryProviderAccess:
    repository, credential = await integrations.repository_for_project(
        project_id=project_id, repository_id=repository_id
    )
    return RepositoryProviderAccess(repository.slug, credential)


def require_repository_provider_access(value: object) -> RepositoryProviderAccess:
    if not isinstance(value, RepositoryProviderAccess):
        raise TypeError("External delivery operation has invalid prepared access.")
    return value


def workflow(value: dict[str, object]) -> WorkflowProjection:
    return WorkflowProjection(
        id=str(value.get("id", "")),
        name=_string(value.get("name")),
        path=_string(value.get("path")),
        state=_string(value.get("state")),
        html_url=_https(value.get("html_url")),
    )


def workflow_run(value: dict[str, object]) -> WorkflowRunProjection:
    try:
        status = WorkflowRunStatus(_string(value.get("status")))
    except ValueError as error:
        raise HubApplicationError(
            "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
        ) from error
    return WorkflowRunProjection(
        id=_identifier(value.get("id")),
        workflow_id=_identifier(value.get("workflow_id")),
        workflow_name=_string(value.get("name")),
        status=status.value,
        conclusion=_optional_string(value.get("conclusion")),
        event=_string(value.get("event")),
        branch=_string(value.get("head_branch")),
        commit_sha=_string(value.get("head_sha")),
        web_url=_https(value.get("html_url")),
        created_at=_datetime(value.get("created_at")),
        updated_at=_datetime(value.get("updated_at")),
    )


def deployment(value: dict[str, object]) -> DeploymentProjection:
    status = value.get("latest_status")
    latest = status if isinstance(status, dict) else {}
    created = _datetime(value.get("created_at"))
    updated = _datetime(latest.get("created_at")) if latest.get("created_at") else created
    return DeploymentProjection(
        id=_identifier(value.get("id")),
        environment=_required_string(value.get("environment")),
        state=_required_string(latest.get("state")) if latest.get("state") else "queued",
        ref=_string(value.get("ref")),
        commit_sha=_string(value.get("sha")),
        web_url=_optional_https(latest.get("target_url")),
        created_at=created,
        updated_at=updated,
    )


def _identifier(value: object) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        return value
    raise HubApplicationError(
        "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
    )


def _string(value: object) -> str:
    return value if isinstance(value, str) else ""


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _required_string(value: object) -> str:
    if isinstance(value, str) and value.strip():
        return value
    raise HubApplicationError(
        "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
    )


def _https(value: object) -> str:
    if isinstance(value, str) and value.startswith("https://"):
        return value
    raise HubApplicationError(
        "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
    )


def _optional_https(value: object) -> str | None:
    if value is None:
        return None
    return _https(value)


def _datetime(value: object) -> datetime:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed
        except ValueError:
            pass
    raise HubApplicationError(
        "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
    )
