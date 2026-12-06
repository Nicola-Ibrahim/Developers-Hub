from hub.application.delivery.list_deployments.query import ListDeploymentsQuery
from hub.application.delivery.provider import connector_for, deployment
from hub.application.interfaces.delivery import DeploymentDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class ListDeploymentsHandler(QueryHandler[ListDeploymentsQuery]):
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListDeploymentsQuery) -> tuple[DeploymentDetails, ...]:
        assert query.project_id is not None
        assert query.actor_id is not None
        slug, credential = await connector_for(
            self.integrations, query.actor_id, query.project_id, query.repository_id, write=False
        )
        rows = await self.github.list_deployments(credential.access_token, slug)
        return tuple(deployment(row, query.repository_id) for row in rows)
