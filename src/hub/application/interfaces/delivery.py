"""Validated GitHub delivery records returned by the provider port."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class GitHubWorkflow(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: str
    name: str
    path: str
    state: str
    html_url: str


class GitHubWorkflowRun(BaseModel):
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


class GitHubDeployment(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: str
    environment: str
    state: str
    ref: str
    commit_sha: str
    web_url: str | None
    created_at: datetime
    updated_at: datetime
