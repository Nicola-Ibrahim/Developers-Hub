from typing import ClassVar

from hub.application.delivery.provider import connector_for, require_repository_provider_access
from hub.application.delivery.trigger_workflow.command import TriggerWorkflowCommand
from hub.application.delivery.trigger_workflow.result import WorkflowTriggered
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import command_handler


@command_handler(TriggerWorkflowCommand)
class TriggerWorkflowHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, command: TriggerWorkflowCommand) -> WorkflowTriggered:
        prepared = await self.prepare_external(command)
        return await self.execute_external(command, prepared)

    async def prepare_external(self, command: TriggerWorkflowCommand) -> RepositoryProviderAccess:
        assert command.project_id is not None
        assert command.actor_id is not None
        if any(len(key) > 100 or len(value) > 1000 for key, value in command.inputs.items()):
            from hub.application.shared.errors import PlatformRequestError

            raise PlatformRequestError("workflow_input_invalid", "Workflow inputs are invalid", 422)
        return await connector_for(
            self.integrations,
            command.project_id,
            command.repository_id,
        )

    async def execute_external(
        self, command: TriggerWorkflowCommand, prepared: object
    ) -> WorkflowTriggered:
        access = require_repository_provider_access(prepared)
        await self.github.trigger_workflow(
            access.credential.access_token,
            access.slug,
            command.workflow_id,
            command.branch,
            command.inputs,
        )
        return WorkflowTriggered(command.repository_id, command.workflow_id)
