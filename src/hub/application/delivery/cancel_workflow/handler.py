from typing import ClassVar

from hub.application.delivery.cancel_workflow.command import CancelWorkflowCommand
from hub.application.delivery.cancel_workflow.result import WorkflowRunCancelled
from hub.application.delivery.provider import (
    connector_for,
    require_repository_provider_access,
)
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import command_handler


@command_handler(CancelWorkflowCommand)
class CancelWorkflowHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, command: CancelWorkflowCommand) -> WorkflowRunCancelled:
        prepared = await self.prepare_external(command)
        return await self.execute_external(command, prepared)

    async def prepare_external(self, command: CancelWorkflowCommand) -> RepositoryProviderAccess:
        assert command.project_id is not None
        assert command.actor_id is not None
        return await connector_for(
            self.integrations,
            command.project_id,
            command.repository_id,
        )

    async def execute_external(
        self, command: CancelWorkflowCommand, prepared: object
    ) -> WorkflowRunCancelled:
        access = require_repository_provider_access(prepared)
        await self.github.cancel_workflow(
            access.credential.access_token, access.slug, command.run_id
        )
        return WorkflowRunCancelled(command.repository_id, command.run_id)
