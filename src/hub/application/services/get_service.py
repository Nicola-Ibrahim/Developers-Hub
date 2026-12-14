"""Read a service scoped to its project."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.services import ServiceRepository
from hub.application.services.create_service import ServiceResult, _result
from hub.application.shared.errors import HubApplicationError
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetServiceQuery(BaseModel, Query[ServiceResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="services.get", resource="service"
    )
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    project_id: UUID
    service_id: UUID


@query_handler(GetServiceQuery)
class GetServiceHandler:
    def __init__(self, services: ServiceRepository) -> None:
        self._services = services

    async def execute(self, query: GetServiceQuery) -> ServiceResult:
        service = await self._services.get(
            project_id=query.project_id,
            service_id=query.service_id,
        )
        if service is None:
            raise HubApplicationError("service_not_found", "Service not found", kind="not_found")
        active_releases = await self._services.list_active_releases(
            project_id=query.project_id,
            service_ids=(service.id,),
        )
        return _result(service, active_releases)
