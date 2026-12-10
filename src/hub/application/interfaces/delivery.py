"""Provider-neutral delivery query and execution records."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class WorkflowRunStatus(StrEnum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    WAITING = "waiting"
    REQUESTED = "requested"
    PENDING = "pending"


@dataclass(frozen=True, slots=True)
class WorkflowDetails:
    id: str
    name: str
    path: str
    state: str
    html_url: str


@dataclass(frozen=True, slots=True)
class WorkflowRunDetails:
    id: str
    workflow_id: str
    workflow_name: str
    status: str
    conclusion: str | None
    event: str
    branch: str
    commit_sha: str
    web_url: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DeploymentDetails:
    id: str
    environment: str
    state: str
    ref: str
    commit_sha: str
    web_url: str | None
    created_at: datetime
    updated_at: datetime
