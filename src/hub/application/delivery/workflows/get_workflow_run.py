from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.source_control import (
    GitHubProvider,
    SourceControlRepository,
)
from hub.application.shared.external_execution import ExternalCall
from hub.application.source_control.repositories.provider_access import (
    get_repository_provider_access,
)
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class GetWorkflowRunResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: str
    workflow_id: str
    workflow_name: str
    display_title: str | None = None
    operation_id: UUID | None = None
    build_id: UUID | None = None
    status: str
    conclusion: str | None
    event: str
    branch: str
    commit_sha: str
    web_url: str
    created_at: datetime
    updated_at: datetime


class GetWorkflowRunQuery(BaseModel, Query[GetWorkflowRunResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.workflow_runs.get", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")


@external_query_handler(GetWorkflowRunQuery)
class GetWorkflowRunHandler:
    def __init__(
        self,
        integrations: SourceControlRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, query: GetWorkflowRunQuery
    ) -> ExternalCall[GetWorkflowRunResult]:
        access = await get_repository_provider_access(
            self.integrations, project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> GetWorkflowRunResult:
            row = await github.get_workflow_run(access.installation, access.slug, query.run_id)
            return GetWorkflowRunResult(
                id=row.id,
                workflow_id=row.workflow_id,
                workflow_name=row.workflow_name,
                display_title=row.display_title,
                operation_id=row.operation_id,
                build_id=row.build_id,
                status=row.status,
                conclusion=row.conclusion,
                event=row.event,
                branch=row.branch,
                commit_sha=row.commit_sha,
                web_url=row.web_url,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )

        return ExternalCall(invoke)
