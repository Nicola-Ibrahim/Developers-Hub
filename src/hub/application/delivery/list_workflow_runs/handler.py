from typing import ClassVar

from hub.application.delivery.list_workflow_runs.query import ListWorkflowRunsQuery
from hub.application.delivery.provider import (
    connector_for,
    require_repository_provider_access,
    workflow_run,
)
from hub.application.interfaces.delivery import WorkflowRunDetails
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import query_handler


@query_handler(ListWorkflowRunsQuery)
class ListWorkflowRunsHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListWorkflowRunsQuery) -> tuple[WorkflowRunDetails, ...]:
        prepared = await self.prepare_external(query)
        return await self.execute_external(query, prepared)

    async def prepare_external(self, query: ListWorkflowRunsQuery) -> RepositoryProviderAccess:
        assert query.project_id is not None
        assert query.actor_id is not None
        return await connector_for(self.integrations, query.project_id, query.repository_id)

    async def execute_external(
        self, query: ListWorkflowRunsQuery, prepared: object
    ) -> tuple[WorkflowRunDetails, ...]:
        access = require_repository_provider_access(prepared)
        rows = await self.github.list_workflow_runs(
            access.credential.access_token, access.slug, query.workflow_id
        )
        return tuple(workflow_run(row, query.repository_id) for row in rows)
