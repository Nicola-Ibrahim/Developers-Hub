from hub.application.delivery.list_workflow_runs.query import ListWorkflowRunsQuery
from hub.application.delivery.provider import connector_for, workflow_run
from hub.application.interfaces.delivery import WorkflowRunDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import query_handler


@query_handler(ListWorkflowRunsQuery)
class ListWorkflowRunsHandler:
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListWorkflowRunsQuery) -> tuple[WorkflowRunDetails, ...]:
        assert query.project_id is not None
        assert query.actor_id is not None
        slug, credential = await connector_for(
            self.integrations, query.project_id, query.repository_id
        )
        rows = await self.github.list_workflow_runs(
            credential.access_token, slug, query.workflow_id
        )
        return tuple(workflow_run(row, query.repository_id) for row in rows)
