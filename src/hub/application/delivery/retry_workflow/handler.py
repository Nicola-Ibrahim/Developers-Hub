from hub.application.delivery.provider import connector_for
from hub.application.delivery.retry_workflow.command import RetryWorkflowCommand
from hub.application.delivery.retry_workflow.result import WorkflowRunRetried
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import CommandHandler


class RetryWorkflowHandler(CommandHandler[RetryWorkflowCommand]):
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, command: RetryWorkflowCommand) -> WorkflowRunRetried:
        assert command.project_id is not None
        assert command.actor_id is not None
        slug, credential = await connector_for(
            self.integrations,
            command.actor_id,
            command.project_id,
            command.repository_id,
            write=True,
        )
        await self.github.retry_workflow(credential.access_token, slug, command.run_id)
        return WorkflowRunRetried(command.repository_id, command.run_id)
