from hub.application.delivery.get_workflow_logs.query import GetWorkflowLogs
from hub.application.delivery.provider import connector_for
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class GetWorkflowLogsHandler(QueryHandler[GetWorkflowLogs]):
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetWorkflowLogs) -> tuple[tuple[str, str], ...]:
        slug, credential = await connector_for(
            self.integrations, query.access, query.repository_id, write=False
        )
        return await self.github.get_workflow_logs(credential.access_token, slug, query.run_id)
