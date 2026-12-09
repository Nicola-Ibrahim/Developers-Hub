from typing import ClassVar

from hub.application.delivery.get_workflow_run.query import GetWorkflowRunQuery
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


@query_handler(GetWorkflowRunQuery)
class GetWorkflowRunHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetWorkflowRunQuery) -> WorkflowRunDetails:
        prepared = await self.prepare_external(query)
        return await self.execute_external(query, prepared)

    async def prepare_external(self, query: GetWorkflowRunQuery) -> RepositoryProviderAccess:
        assert query.project_id is not None
        assert query.actor_id is not None
        return await connector_for(self.integrations, query.project_id, query.repository_id)

    async def execute_external(
        self, query: GetWorkflowRunQuery, prepared: object
    ) -> WorkflowRunDetails:
        access = require_repository_provider_access(prepared)
        return workflow_run(
            await self.github.get_workflow_run(
                access.credential.access_token, access.slug, query.run_id
            ),
            query.repository_id,
        )
