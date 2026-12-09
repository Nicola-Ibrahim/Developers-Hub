from typing import ClassVar

from hub.application.delivery.get_deployment.query import GetDeploymentQuery
from hub.application.delivery.provider import (
    connector_for,
    deployment,
    require_repository_provider_access,
)
from hub.application.interfaces.delivery import DeploymentDetails
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProviderAccess,
)
from shared.mediator import query_handler


@query_handler(GetDeploymentQuery)
class GetDeploymentHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: GetDeploymentQuery) -> DeploymentDetails:
        prepared = await self.prepare_external(query)
        return await self.execute_external(query, prepared)

    async def prepare_external(self, query: GetDeploymentQuery) -> RepositoryProviderAccess:
        assert query.project_id is not None
        assert query.actor_id is not None
        return await connector_for(self.integrations, query.project_id, query.repository_id)

    async def execute_external(
        self, query: GetDeploymentQuery, prepared: object
    ) -> DeploymentDetails:
        access = require_repository_provider_access(prepared)
        row = await self.github.get_deployment(
            access.credential.access_token, access.slug, query.deployment_id
        )
        return deployment(row, query.repository_id)
