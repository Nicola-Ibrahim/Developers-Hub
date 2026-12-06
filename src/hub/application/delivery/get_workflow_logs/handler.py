from hub.application.delivery.get_workflow_logs.query import GetWorkflowLogsQuery
from hub.application.delivery.provider import connector_for
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class GetWorkflowLogsHandler(QueryHandler[GetWorkflowLogsQuery]):
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetWorkflowLogsQuery) -> tuple[tuple[str, str], ...]:
        assert query.project_id is not None
        assert query.actor_id is not None
        slug, credential = await connector_for(
            self.integrations, query.actor_id, query.project_id, query.repository_id, write=False
        )
        return await self.github.get_workflow_logs(credential.access_token, slug, query.run_id)
