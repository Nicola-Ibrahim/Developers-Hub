from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.shared.external_execution import ExternalCall
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class DeploymentResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: str
    environment: str
    state: str
    ref: str
    commit_sha: str
    web_url: str | None
    created_at: datetime
    updated_at: datetime


class ListDeploymentsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[DeploymentResult, ...]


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
        access = await self.integrations.get_repository_provider_access(
            project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> ListDeploymentsResult:
            rows = await github.list_deployments(access.access_token, access.slug)
            return ListDeploymentsResult(
                items=tuple(
                    DeploymentResult(
                        id=row.id,
                        environment=row.environment,
                        state=row.state,
                        ref=row.ref,
                        commit_sha=row.commit_sha,
                        web_url=row.web_url,
                        created_at=row.created_at,
                        updated_at=row.updated_at,
                    )
                    for row in rows
                )
            )

        return ExternalCall(invoke)
