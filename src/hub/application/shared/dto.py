"""Transport-independent values exchanged with provisioning workflows."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import UUID

type ProjectMemberDetails = tuple[UUID, str, str, bool]
AcceptedDatabaseStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]

if TYPE_CHECKING:
    from hub.application.resources.catalog import (
        PostgresOption,
    )


@dataclass(frozen=True, slots=True)
class CatalogResult:
    project_id: UUID
    templates: tuple["PostgresOption", ...] = ()
    message: str = "No verified provisioning provider is enabled; requests are disabled"


@dataclass(frozen=True, slots=True)
class AcceptedDatabaseRequest:
    resource_id: UUID
    operation_id: UUID
    status: AcceptedDatabaseStatus = "pending"
