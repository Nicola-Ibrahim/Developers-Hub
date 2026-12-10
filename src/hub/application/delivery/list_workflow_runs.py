from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.delivery.provider import (
    connector_for,
    workflow_run,
)
from hub.application.interfaces.delivery import WorkflowRunProjection
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.interfaces.provider_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class ListWorkflowRunsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[WorkflowRunProjection, ...]


class ListWorkflowRunsQuery(BaseModel, Query[ListWorkflowRunsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.workflow_runs.list", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID
    workflow_id: str | None = Field(default=None, pattern=r"^[0-9]{1,20}$")


@external_query_handler(ListWorkflowRunsQuery)
class ListWorkflowRunsHandler:
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, query: ListWorkflowRunsQuery
    ) -> ExternalCall[ListWorkflowRunsResult]:
        access = await connector_for(self.integrations, query.project_id, query.repository_id)
        github = self.github

        async def invoke() -> ListWorkflowRunsResult:
            rows = await github.list_workflow_runs(
                access.credential.access_token, access.slug, query.workflow_id
            )
            return ListWorkflowRunsResult(items=tuple(workflow_run(row) for row in rows))

        return ExternalCall(invoke)
