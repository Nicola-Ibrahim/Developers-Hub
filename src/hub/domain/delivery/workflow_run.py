"""A workflow execution owned by an external CI/CD provider."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from hub.domain.errors import DomainError


class WorkflowRunStatus(StrEnum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    WAITING = "waiting"
    REQUESTED = "requested"
    PENDING = "pending"


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    id: UUID
    repository_id: UUID
    provider_run_id: str
    workflow_id: str
    workflow_name: str
    status: WorkflowRunStatus
    conclusion: str | None
    event: str
    branch: str
    commit_sha: str
    web_url: str
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if not self.provider_run_id or not self.workflow_id:
            raise DomainError("External workflow run and workflow identifiers are required.")
        if not self.web_url.startswith("https://"):
            raise DomainError("Workflow run URL must use HTTPS.")
