from hub.application.delivery.get_deployment.query import GetDeploymentQuery
from hub.application.delivery.provider import connector_for, deployment
from hub.application.interfaces.delivery import DeploymentDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class GetDeploymentHandler(QueryHandler[GetDeploymentQuery]):
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetDeploymentQuery) -> DeploymentDetails:
        assert query.project_id is not None
        assert query.actor_id is not None
        slug, credential = await connector_for(
            self.integrations, query.actor_id, query.project_id, query.repository_id, write=False
        )
        row = await self.github.get_deployment(credential.access_token, slug, query.deployment_id)
        return deployment(row, query.repository_id)
