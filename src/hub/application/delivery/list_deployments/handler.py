from hub.application.delivery.list_deployments.query import ListDeployments
from hub.application.delivery.provider import connector_for, deployment
from hub.application.interfaces.delivery import DeliveryRecordStore, DeploymentDetails
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from shared.mediator import QueryHandler


class ListDeploymentsHandler(QueryHandler[ListDeployments]):
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
        records: DeliveryRecordStore,
    ) -> None:
        self.integrations, self.github, self.records = integrations, github, records

    async def execute(self, query: ListDeployments) -> tuple[DeploymentDetails, ...]:
        slug, credential = await connector_for(
            self.integrations, query.access, query.repository_id, write=False
        )
        rows = await self.github.list_deployments(credential.access_token, slug)
        values = tuple(deployment(row, query.repository_id) for row in rows)
        for value in values:
            await self.records.record_deployment(query.repository_id, value)
        return values
