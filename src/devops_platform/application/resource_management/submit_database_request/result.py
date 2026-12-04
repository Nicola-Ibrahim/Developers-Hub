from dataclasses import dataclass
from typing import Literal
from uuid import UUID

AcceptedDatabaseStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]


@dataclass(frozen=True, slots=True)
class AcceptedDatabaseRequest:
    resource_id: UUID
    operation_id: UUID
    status: AcceptedDatabaseStatus = "pending"


__all__ = ["AcceptedDatabaseRequest"]
