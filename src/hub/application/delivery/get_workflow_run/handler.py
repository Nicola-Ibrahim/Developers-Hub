from hub.application.delivery.get_workflow_run.query import GetWorkflowRun
from hub.application.delivery.provider import connector_for, workflow_run
from hub.application.interfaces.delivery import DeliveryRecordStore, WorkflowRunDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class GetWorkflowRunHandler(QueryHandler[GetWorkflowRun]):
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
        records: DeliveryRecordStore,
    ) -> None:
        self.integrations, self.github, self.records = integrations, github, records

    async def execute(self, query: GetWorkflowRun) -> WorkflowRunDetails:
        slug, credential = await connector_for(
            self.integrations, query.access, query.repository_id, write=False
        )
        details = workflow_run(
            await self.github.get_workflow_run(credential.access_token, slug, query.run_id),
            query.repository_id,
        )
        await self.records.record_workflow_run(query.repository_id, details)
        return details
