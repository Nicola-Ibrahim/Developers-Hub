from abc import ABC, abstractmethod
from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.mediator import AuthorizationMetadata, Query, query_handler


class SourceControlConnectionDetails(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime
    connected: bool


class ListSourceControlConnectionsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[SourceControlConnectionDetails, ...]


class ListSourceControlConnectionsReader(ABC):
    @abstractmethod
    async def list_source_control_connections(
        self, *, project_id: UUID
    ) -> ListSourceControlConnectionsResult: ...


class ListSourceControlConnectionsQuery(BaseModel, Query[ListSourceControlConnectionsResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.connections.list", resource="repository"
    )

    project_id: UUID


@query_handler(ListSourceControlConnectionsQuery)
class ListSourceControlConnectionsHandler:
    def __init__(self, repository: ListSourceControlConnectionsReader) -> None:
        self.repository = repository

    async def execute(
        self, query: ListSourceControlConnectionsQuery
    ) -> ListSourceControlConnectionsResult:
        return await self.repository.list_source_control_connections(project_id=query.project_id)
