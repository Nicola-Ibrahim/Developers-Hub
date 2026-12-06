from hub.application.delivery.list_workflows.query import ListWorkflowsQuery
from hub.application.delivery.provider import connector_for, workflow
from hub.application.interfaces.delivery import WorkflowDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class ListWorkflowsHandler(QueryHandler[ListWorkflowsQuery]):
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListWorkflowsQuery) -> tuple[WorkflowDetails, ...]:
        assert query.project_id is not None
        assert query.actor_id is not None
        slug, credential = await connector_for(
            self.integrations, query.actor_id, query.project_id, query.repository_id, write=False
        )
        rows = await self.github.list_workflows(credential.access_token, slug)
        return tuple(workflow(row) for row in rows)
