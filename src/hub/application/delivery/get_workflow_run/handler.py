from hub.application.delivery.get_workflow_run.query import GetWorkflowRun
from hub.application.delivery.provider import connector_for, workflow_run
from hub.application.interfaces.delivery import WorkflowRunDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class GetWorkflowRunHandler(QueryHandler[GetWorkflowRun]):
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetWorkflowRun) -> WorkflowRunDetails:
        slug, credential = await connector_for(
            self.integrations, query.access, query.repository_id, write=False
        )
        return workflow_run(
            await self.github.get_workflow_run(credential.access_token, slug, query.run_id),
            query.repository_id,
        )
