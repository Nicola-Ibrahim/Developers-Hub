"""Read the most recent durable verification operation for a customer VPS."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.infrastructure.servers.verify_server import (
    ServerVerificationResult,
    server_verification_result,
)
from hub.application.interfaces.infrastructure import ServerVerificationRepository
from hub.application.shared.errors import HubApplicationError
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetServerVerificationQuery(BaseModel, Query[ServerVerificationResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="infrastructure.servers.read", resource="customer_vps"
    )
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    organization_id: UUID
    server_id: UUID


@query_handler(GetServerVerificationQuery)
class GetServerVerificationHandler:
    def __init__(self, verifications: ServerVerificationRepository) -> None:
        self._verifications = verifications

    async def execute(self, query: GetServerVerificationQuery) -> ServerVerificationResult:
        operation = await self._verifications.get_latest(
            organization_id=query.organization_id,
            server_id=query.server_id,
        )
        if operation is None:
            raise HubApplicationError(
                "verification_not_found",
                "Server verification was not found",
                kind="not_found",
            )
        return server_verification_result(operation)
