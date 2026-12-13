from abc import ABC, abstractmethod
from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import AuthorizationMetadata, Query, query_handler


class ProviderIntegrationDetails(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime
    connected: bool


class ListProviderIntegrationsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[ProviderIntegrationDetails, ...]


class ListProviderIntegrationsReader(ABC):
    @abstractmethod
    async def list_provider_integrations(
        self, *, project_id: UUID
    ) -> ListProviderIntegrationsResult: ...


class ListProviderIntegrationsQuery(BaseModel, Query[ListProviderIntegrationsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.provider.list", resource="repository"
    )

    project_id: UUID


@query_handler(ListProviderIntegrationsQuery)
class ListProviderIntegrationsHandler:
    def __init__(self, repository: ListProviderIntegrationsReader) -> None:
        self.repository = repository

    async def execute(self, query: ListProviderIntegrationsQuery) -> ListProviderIntegrationsResult:
        return await self.repository.list_provider_integrations(project_id=query.project_id)
