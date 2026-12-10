"""Provider-neutral delivery query and execution records."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class WorkflowRunStatus(StrEnum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    WAITING = "waiting"
    REQUESTED = "requested"
    PENDING = "pending"


class WorkflowProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    id: str
    name: str
    path: str
    state: str
    html_url: str


class WorkflowRunProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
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


class DeploymentProjection(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    id: str
    environment: str
    state: str
    ref: str
    commit_sha: str
    web_url: str | None
    created_at: datetime
    updated_at: datetime
