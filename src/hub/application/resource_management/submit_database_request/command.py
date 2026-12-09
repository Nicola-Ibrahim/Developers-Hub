from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from shared.mediator import Command


@dataclass(frozen=True)
class DatabaseRequest:
    project_id: UUID
    environment_id: UUID
    display_name: str
    template_id: str
    version: str
    target_id: str
    size_id: str
    ttl_seconds: int


class RequestTemporaryDatabaseCommand(BaseModel, Command[AcceptedDatabaseRequest]):
    authorization_action: ClassVar[str] = "resources.database.request"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    actor_id: UUID | None = None
    project_id: UUID | None = None
    request: DatabaseRequest
    idempotency_key: str
    now: datetime
