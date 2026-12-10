from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.delivery.provider import (
    connector_for,
    workflow,
)
from hub.application.interfaces.delivery import WorkflowProjection
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.interfaces.provider_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class ListWorkflowsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[WorkflowProjection, ...]


class ListWorkflowsQuery(BaseModel, Query[ListWorkflowsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.workflows.list", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID


@external_query_handler(ListWorkflowsQuery)
class ListWorkflowsHandler:
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, query: ListWorkflowsQuery
    ) -> ExternalCall[ListWorkflowsResult]:
        access = await connector_for(self.integrations, query.project_id, query.repository_id)
        github = self.github

        async def invoke() -> ListWorkflowsResult:
            rows = await github.list_workflows(access.credential.access_token, access.slug)
            return ListWorkflowsResult(items=tuple(workflow(row) for row in rows))

        return ExternalCall(invoke)
