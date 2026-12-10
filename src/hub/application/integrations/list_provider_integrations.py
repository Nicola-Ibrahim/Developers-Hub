from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    IntegrationRepository,
    ProviderIntegrationProjection,
)
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListProviderIntegrationsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[ProviderIntegrationProjection, ...]


class ListProviderIntegrationsQuery(BaseModel, Query[ListProviderIntegrationsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.provider.list", resource="repository"
    )

    project_id: UUID


@query_handler(ListProviderIntegrationsQuery)
class ListProviderIntegrationsHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListProviderIntegrationsQuery) -> ListProviderIntegrationsResult:
        return ListProviderIntegrationsResult(
            items=await self.repository.list_provider_integrations(project_id=query.project_id)
        )
