"""List recent Hub-managed deployment progress for one connected repository."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.delivery.deployments.get_managed_deployment import ManagedDeploymentResult
from hub.application.interfaces.delivery import DeploymentReader
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListManagedDeploymentsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[ManagedDeploymentResult, ...]


class ListManagedDeploymentsQuery(BaseModel, Query[ListManagedDeploymentsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.deployments.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID
    limit: int = Field(default=50, ge=1, le=100)


@query_handler(ListManagedDeploymentsQuery)
class ListManagedDeploymentsHandler:
    def __init__(self, reader: DeploymentReader) -> None:
        self._reader = reader

    async def execute(self, query: ListManagedDeploymentsQuery) -> ListManagedDeploymentsResult:
        results = await self._reader.list_results(
            project_id=query.project_id,
            repository_id=query.repository_id,
            limit=query.limit,
        )
        return ListManagedDeploymentsResult(items=results)
