from hub.application.delivery.list_workflow_runs.query import ListWorkflowRuns
from hub.application.delivery.provider import connector_for, workflow_run
from hub.application.interfaces.delivery import WorkflowRunDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class ListWorkflowRunsHandler(QueryHandler[ListWorkflowRuns]):
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListWorkflowRuns) -> tuple[WorkflowRunDetails, ...]:
        slug, credential = await connector_for(
            self.integrations, query.access, query.repository_id, write=False
        )
        rows = await self.github.list_workflow_runs(
            credential.access_token, slug, query.workflow_id
        )
        return tuple(workflow_run(row, query.repository_id) for row in rows)
