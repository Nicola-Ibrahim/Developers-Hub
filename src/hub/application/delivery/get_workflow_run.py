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


class GetWorkflowRunResult(WorkflowRunProjection):
    pass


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
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, query: GetWorkflowRunQuery
    ) -> ExternalCall[GetWorkflowRunResult]:
        access = await connector_for(self.integrations, query.project_id, query.repository_id)
        github = self.github

        async def invoke() -> GetWorkflowRunResult:
            row = await github.get_workflow_run(
                access.credential.access_token, access.slug, query.run_id
            )
            return GetWorkflowRunResult.model_validate(workflow_run(row).model_dump())

        return ExternalCall(invoke)
