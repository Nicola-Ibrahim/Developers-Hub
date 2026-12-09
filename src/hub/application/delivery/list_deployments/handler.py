from typing import ClassVar

from hub.application.delivery.list_deployments.query import ListDeploymentsQuery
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


@query_handler(ListDeploymentsQuery)
class ListDeploymentsHandler:
    external_provider_operation: ClassVar[bool] = True

    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def execute(self, query: ListDeploymentsQuery) -> tuple[DeploymentDetails, ...]:
        prepared = await self.prepare_external(query)
        return await self.execute_external(query, prepared)

    async def prepare_external(self, query: ListDeploymentsQuery) -> RepositoryProviderAccess:
        assert query.project_id is not None
        assert query.actor_id is not None
        return await connector_for(self.integrations, query.project_id, query.repository_id)

    async def execute_external(
        self, query: ListDeploymentsQuery, prepared: object
    ) -> tuple[DeploymentDetails, ...]:
        access = require_repository_provider_access(prepared)
        rows = await self.github.list_deployments(access.credential.access_token, access.slug)
        return tuple(deployment(row, query.repository_id) for row in rows)
