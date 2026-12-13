from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.integrations.repository_provider_access import get_repository_provider_access
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.shared.external_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class WorkflowResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: str
    name: str
    path: str
    state: str
    html_url: str


class ListWorkflowsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[WorkflowResult, ...]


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
        access = await get_repository_provider_access(
            self.integrations, project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> ListWorkflowsResult:
            rows = await github.list_workflows(access.credential, access.slug)
            return ListWorkflowsResult(
                items=tuple(
                    WorkflowResult(
                        id=row.id,
                        name=row.name,
                        path=row.path,
                        state=row.state,
                        html_url=row.html_url,
                    )
                    for row in rows
                )
            )

        return ExternalCall(invoke)
