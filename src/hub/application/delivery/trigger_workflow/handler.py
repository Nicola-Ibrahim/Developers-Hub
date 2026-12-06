from hub.application.delivery.provider import connector_for
from hub.application.delivery.trigger_workflow.command import TriggerWorkflowCommand
from hub.application.delivery.trigger_workflow.result import WorkflowTriggered
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import CommandHandler


class TriggerWorkflowHandler(CommandHandler[TriggerWorkflowCommand]):
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, command: TriggerWorkflowCommand) -> WorkflowTriggered:
        assert command.project_id is not None
        assert command.actor_id is not None
        if any(len(key) > 100 or len(value) > 1000 for key, value in command.inputs.items()):
            from hub.application.shared.errors import PlatformRequestError

            raise PlatformRequestError("workflow_input_invalid", "Workflow inputs are invalid", 422)
        slug, credential = await connector_for(
            self.integrations,
            command.actor_id,
            command.project_id,
            command.repository_id,
            write=True,
        )
        await self.github.trigger_workflow(
            credential.access_token,
            slug,
            command.workflow_id,
            command.branch,
            command.inputs,
        )
        return WorkflowTriggered(command.repository_id, command.workflow_id)
