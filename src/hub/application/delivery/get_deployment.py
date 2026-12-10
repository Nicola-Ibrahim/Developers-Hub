from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.delivery.provider import (
    connector_for,
    deployment,
)
from hub.application.interfaces.delivery import DeploymentDetails
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.interfaces.provider_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class GetDeploymentQuery(BaseModel, Query[DeploymentDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.deployments.get", resource="workflow"
    )

    project_id: UUID
    repository_id: UUID
    deployment_id: str = Field(pattern=r"^[0-9]{1,20}$")


@external_query_handler(GetDeploymentQuery)
class GetDeploymentHandler:
    def __init__(
        self,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(self, query: GetDeploymentQuery) -> ExternalCall[DeploymentDetails]:
        access = await connector_for(self.integrations, query.project_id, query.repository_id)
        github = self.github

        async def invoke() -> DeploymentDetails:
            row = await github.get_deployment(
                access.credential.access_token, access.slug, query.deployment_id
            )
            return deployment(row)

        return ExternalCall(invoke)
