from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from devops_platform.application.shared.dto import AccessContext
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


class RequestTemporaryDatabase(BaseModel, Command[AcceptedDatabaseRequest]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext
    request: DatabaseRequest
    idempotency_key: str
    now: datetime
