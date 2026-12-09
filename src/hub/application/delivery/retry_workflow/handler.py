from typing import ClassVar

from hub.application.delivery.provider import connector_for, require_repository_provider_access
from hub.application.delivery.retry_workflow.command import RetryWorkflowCommand
from hub.application.delivery.retry_workflow.result import WorkflowRunRetried
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import command_handler


@command_handler(RetryWorkflowCommand)
class RetryWorkflowHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, command: RetryWorkflowCommand) -> WorkflowRunRetried:
        prepared = await self.prepare_external(command)
        return await self.execute_external(command, prepared)

    async def prepare_external(self, command: RetryWorkflowCommand) -> RepositoryProviderAccess:
        assert command.project_id is not None
        assert command.actor_id is not None
        return await connector_for(
            self.integrations,
            command.project_id,
            command.repository_id,
        )

    async def execute_external(
        self, command: RetryWorkflowCommand, prepared: object
    ) -> WorkflowRunRetried:
        access = require_repository_provider_access(prepared)
        await self.github.retry_workflow(
            access.credential.access_token, access.slug, command.run_id
        )
        return WorkflowRunRetried(command.repository_id, command.run_id)
