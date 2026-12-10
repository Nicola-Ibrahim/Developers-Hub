from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.delivery.provider import (
    connector_for,
    deployment,
)
from hub.application.interfaces.delivery import DeploymentProjection
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.interfaces.provider_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class ListDeploymentsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[DeploymentProjection, ...]


class ListDeploymentsQuery(BaseModel, Query[ListDeploymentsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.deployments.list", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID


@external_query_handler(ListDeploymentsQuery)
class ListDeploymentsHandler:
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(
        self, query: ListDeploymentsQuery
    ) -> ExternalCall[ListDeploymentsResult]:
        access = await connector_for(self.integrations, query.project_id, query.repository_id)
        github = self.github

        async def invoke() -> ListDeploymentsResult:
            rows = await github.list_deployments(access.credential.access_token, access.slug)
            return ListDeploymentsResult(items=tuple(deployment(row) for row in rows))

        return ExternalCall(invoke)
