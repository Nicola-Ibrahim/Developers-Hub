"""Shared mapping and connector authorization for external delivery calls."""

import re
from datetime import datetime
from uuid import UUID

from hub.application.interfaces.delivery import (
    DeploymentDetails,
    WorkflowDetails,
    WorkflowRunDetails,
)
from hub.application.interfaces.integrations import (
    IntegrationRepository,
    RepositoryProviderAccess,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.delivery.deployment import Deployment
from hub.domain.delivery.workflow_run import WorkflowRun, WorkflowRunStatus
from hub.domain.errors import DomainError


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


def workflow(value: dict[str, object]) -> WorkflowDetails:
    return WorkflowDetails(
        id=str(value.get("id", "")),
        name=_string(value.get("name")),
        path=_string(value.get("path")),
        state=_string(value.get("state")),
        html_url=_https(value.get("html_url")),
    )


def workflow_run(value: dict[str, object], repository_id: UUID) -> WorkflowRunDetails:
    now_created, now_updated = (
        _datetime(value.get("created_at")),
        _datetime(value.get("updated_at")),
    )
    try:
        run = WorkflowRun(
            repository_id=repository_id,
            provider_run_id=_identifier(value.get("id")),
            workflow_id=_identifier(value.get("workflow_id")),
            workflow_name=_string(value.get("name")),
            status=WorkflowRunStatus(_string(value.get("status"))),
            conclusion=_optional_string(value.get("conclusion")),
            event=_string(value.get("event")),
            branch=_string(value.get("head_branch")),
            commit_sha=_string(value.get("head_sha")),
            web_url=_https(value.get("html_url")),
            created_at=now_created,
            updated_at=now_updated,
        )
    except (DomainError, ValueError) as error:
        raise PlatformRequestError(
            "provider_response_invalid", "GitHub response was invalid", 502
        ) from error
    return WorkflowRunDetails(
        id=run.provider_run_id,
        workflow_id=run.workflow_id,
        workflow_name=run.workflow_name,
        status=run.status.value,
        conclusion=run.conclusion,
        event=run.event,
        branch=run.branch,
        commit_sha=run.commit_sha,
        web_url=run.web_url,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def deployment(value: dict[str, object], repository_id: UUID) -> DeploymentDetails:
    status = value.get("latest_status")
    latest = status if isinstance(status, dict) else {}
    created = _datetime(value.get("created_at"))
    updated = _datetime(latest.get("created_at")) if latest.get("created_at") else created
    try:
        record = Deployment(
            repository_id=repository_id,
            provider_deployment_id=_identifier(value.get("id")),
            environment=_string(value.get("environment")),
            state=_string(latest.get("state")) or "queued",
            ref=_string(value.get("ref")),
            commit_sha=_string(value.get("sha")),
            web_url=_optional_https(latest.get("target_url")),
            created_at=created,
            updated_at=updated,
        )
    except DomainError as error:
        raise PlatformRequestError(
            "provider_response_invalid", "GitHub response was invalid", 502
        ) from error
    return DeploymentDetails(
        id=record.provider_deployment_id,
        environment=record.environment,
        state=record.state,
        ref=record.ref,
        commit_sha=record.commit_sha,
        web_url=record.web_url,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _identifier(value: object) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        return value
    raise PlatformRequestError("provider_response_invalid", "GitHub response was invalid", 502)


def _string(value: object) -> str:
    return value if isinstance(value, str) else ""


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _https(value: object) -> str:
    if isinstance(value, str) and value.startswith("https://"):
        return value
    raise PlatformRequestError("provider_response_invalid", "GitHub response was invalid", 502)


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
    raise PlatformRequestError("provider_response_invalid", "GitHub response was invalid", 502)
