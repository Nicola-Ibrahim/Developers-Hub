from typing import ClassVar

from hub.application.delivery.get_workflow_logs.query import GetWorkflowLogsQuery
from hub.application.delivery.provider import connector_for, require_repository_provider_access
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import query_handler


@query_handler(GetWorkflowLogsQuery)
class GetWorkflowLogsHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetWorkflowLogsQuery) -> tuple[tuple[str, str], ...]:
        prepared = await self.prepare_external(query)
        return await self.execute_external(query, prepared)

    async def prepare_external(self, query: GetWorkflowLogsQuery) -> RepositoryProviderAccess:
        assert query.project_id is not None
        assert query.actor_id is not None
        return await connector_for(self.integrations, query.project_id, query.repository_id)

    async def execute_external(
        self, query: GetWorkflowLogsQuery, prepared: object
    ) -> tuple[tuple[str, str], ...]:
        access = require_repository_provider_access(prepared)
        return await self.github.get_workflow_logs(
            access.credential.access_token, access.slug, query.run_id
        )
