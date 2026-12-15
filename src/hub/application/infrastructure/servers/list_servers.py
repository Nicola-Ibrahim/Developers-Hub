"""List VPS targets for one authorized customer organization."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.infrastructure.servers.register_server import (
    CustomerVpsResult,
    customer_vps_result,
)
from hub.application.interfaces.infrastructure import CustomerVpsRepository
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListServersResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[CustomerVpsResult, ...]


class ListServersQuery(BaseModel, Query[ListServersResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="infrastructure.servers.list", resource="customer_vps"
    )
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    organization_id: UUID


@query_handler(ListServersQuery)
class ListServersHandler:
    def __init__(self, servers: CustomerVpsRepository) -> None:
        self._servers = servers

    async def execute(self, query: ListServersQuery) -> ListServersResult:
        servers = await self._servers.list(organization_id=query.organization_id)
        return ListServersResult(items=tuple(customer_vps_result(server) for server in servers))
