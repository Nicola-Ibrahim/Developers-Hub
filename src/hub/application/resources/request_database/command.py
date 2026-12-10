from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resources.request_database.result import (
    AcceptedDatabaseRequest,
)
from shared.mediator import Command


@dataclass(frozen=True)
class DatabaseRequest:
    environment_id: UUID
    display_name: str
    template_id: str
    version: str
    target_id: str
    size_id: str
    ttl_seconds: int


class RequestDatabaseCommand(BaseModel, Command[AcceptedDatabaseRequest]):
    authorization_action: ClassVar[str] = "resources.database.request"
    authorization_resource: ClassVar[str] = "resource"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    request: DatabaseRequest
    idempotency_key: str
