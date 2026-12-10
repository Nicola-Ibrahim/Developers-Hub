from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    IntegrationRepository,
    ProviderIntegrationDetails,
)
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListProviderIntegrationsQuery(BaseModel, Query[tuple[ProviderIntegrationDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.provider.list", resource="repository"
    )

    project_id: UUID


@query_handler(ListProviderIntegrationsQuery)
class ListProviderIntegrationsHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(
        self, query: ListProviderIntegrationsQuery
    ) -> tuple[ProviderIntegrationDetails, ...]:
        return await self.repository.list_provider_integrations(project_id=query.project_id)
