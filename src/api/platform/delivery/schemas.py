"""Public provider delivery views and workflow dispatch payload."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from api.core.schemas import Contract


class WorkflowView(Contract):
    id: str
    name: str
    path: str
    state: str
    html_url: str


class WorkflowRunView(Contract):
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


class DeploymentView(Contract):
    id: str
    environment: str
    state: str
    ref: str
    commit_sha: str
    web_url: str | None
    created_at: datetime
    updated_at: datetime


class WorkflowDispatchRequest(Contract):
    branch: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9._/-]+$")
    inputs: dict[str, str] = Field(default_factory=dict, max_length=20)


class WorkflowLogView(Contract):
    name: str
    content: str


class WorkflowActionAccepted(Contract):
    repository_id: UUID
    accepted: bool = True
