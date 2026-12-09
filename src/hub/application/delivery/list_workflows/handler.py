from typing import ClassVar

from hub.application.delivery.list_workflows.query import ListWorkflowsQuery
from hub.application.delivery.provider import (
    connector_for,
    require_repository_provider_access,
    workflow,
)
from hub.application.interfaces.delivery import WorkflowDetails
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import query_handler


@query_handler(ListWorkflowsQuery)
class ListWorkflowsHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListWorkflowsQuery) -> tuple[WorkflowDetails, ...]:
        prepared = await self.prepare_external(query)
        return await self.execute_external(query, prepared)

    async def prepare_external(self, query: ListWorkflowsQuery) -> RepositoryProviderAccess:
        assert query.project_id is not None
        assert query.actor_id is not None
        return await connector_for(self.integrations, query.project_id, query.repository_id)

    async def execute_external(
        self, query: ListWorkflowsQuery, prepared: object
    ) -> tuple[WorkflowDetails, ...]:
        access = require_repository_provider_access(prepared)
        rows = await self.github.list_workflows(access.credential.access_token, access.slug)
        return tuple(workflow(row) for row in rows)
