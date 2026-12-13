from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.integrations.repository_provider_access import get_repository_provider_access
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.shared.external_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class WorkflowLogResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str
    content: str


class GetWorkflowLogsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[WorkflowLogResult, ...]


class GetWorkflowLogsQuery(BaseModel, Query[GetWorkflowLogsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.workflow_runs.logs.get", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")


@external_query_handler(GetWorkflowLogsQuery)
class GetWorkflowLogsHandler:
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, query: GetWorkflowLogsQuery
    ) -> ExternalCall[GetWorkflowLogsResult]:
        access = await get_repository_provider_access(
            self.integrations, project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> GetWorkflowLogsResult:
            logs = await github.get_workflow_logs(access.credential, access.slug, query.run_id)
            return GetWorkflowLogsResult(
                items=tuple(WorkflowLogResult(name=name, content=content) for name, content in logs)
            )

        return ExternalCall(invoke)
