"""A durable operation within an application workflow run."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

DeliveryStepKind = Literal[
    "repository", "resource", "deployment", "template_update", "preview_cleanup"
]
DeliveryStepStatus = Literal["pending", "running", "succeeded", "failed"]


@dataclass(frozen=True, slots=True)
class DeliveryStep:
    id: UUID
    application_id: UUID
    kind: DeliveryStepKind
    status: DeliveryStepStatus
    attempts: int
    created_at: datetime
    updated_at: datetime
    error_code: str | None = None
