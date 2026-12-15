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


class WorkflowTriggered(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    repository_id: UUID
    workflow_id: str


class TriggerWorkflowCommand(BaseModel, Command[WorkflowTriggered]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.workflows.trigger", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID
    workflow_id: str = Field(pattern=r"^[0-9]{1,20}$")
    branch: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9._/-]+$")
    inputs: dict[str, str] = Field(default_factory=dict, max_length=20)


@external_command_handler(TriggerWorkflowCommand)
class TriggerWorkflowHandler:
    def __init__(self, integrations: SourceControlRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, command: TriggerWorkflowCommand
    ) -> ExternalCall[WorkflowTriggered]:
        if any(len(key) > 100 or len(value) > 1000 for key, value in command.inputs.items()):
            from hub.application.shared.errors import HubApplicationError

            raise HubApplicationError(
                "workflow_input_invalid", "Workflow inputs are invalid", kind="invalid"
            )
        access = await get_repository_provider_access(
            self.integrations,
            project_id=command.project_id,
            repository_id=command.repository_id,
        )
        github = self.github

        async def invoke() -> WorkflowTriggered:
            await github.trigger_workflow(
                access.installation,
                access.slug,
                command.workflow_id,
                command.branch,
                command.inputs,
            )
            return WorkflowTriggered(
                repository_id=command.repository_id, workflow_id=command.workflow_id
            )

        return ExternalCall(invoke)
