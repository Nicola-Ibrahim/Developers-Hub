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
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class WorkflowRunRetried(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    repository_id: UUID
    run_id: str


class RetryWorkflowCommand(BaseModel, Command[WorkflowRunRetried]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.workflow_runs.retry", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")


@external_command_handler(RetryWorkflowCommand)
class RetryWorkflowHandler:
    def __init__(self, integrations: SourceControlRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, command: RetryWorkflowCommand
    ) -> ExternalCall[WorkflowRunRetried]:
        access = await get_repository_provider_access(
            self.integrations,
            project_id=command.project_id,
            repository_id=command.repository_id,
        )
        github = self.github

        async def invoke() -> WorkflowRunRetried:
            await github.retry_workflow(access.installation, access.slug, command.run_id)
            return WorkflowRunRetried(repository_id=command.repository_id, run_id=command.run_id)

        return ExternalCall(invoke)
