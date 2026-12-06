"""Provider-neutral delivery query and execution records."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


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


class DeliveryRecordStore(Protocol):
    async def record_workflow_run(self, repository_id: UUID, run: WorkflowRunDetails) -> None: ...

    async def get_workflow_run(
        self, repository_id: UUID, run_id: str
    ) -> WorkflowRunDetails | None: ...

    async def record_deployment(
        self, repository_id: UUID, deployment: DeploymentDetails
    ) -> None: ...

    async def get_deployment(
        self, repository_id: UUID, deployment_id: str
    ) -> DeploymentDetails | None: ...
