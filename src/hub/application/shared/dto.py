"""Transport-independent values exchanged with provisioning workflows."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AccessContext:
    """Primitive authorization facts resolved by the application boundary."""

    user_id: UUID
    project_id: UUID
    role: Literal["developer", "admin"]
    scopes: frozenset[str]


if TYPE_CHECKING:
    from hub.application.resource_management.catalog.models import (
        PostgresOption,
    )


@dataclass(frozen=True, slots=True)
class BrowserTargetAccess:
    """A browser identity whose target project must be resolved by Platform."""

    user_id: UUID


def require_resolved_access(access: AccessContext | BrowserTargetAccess) -> AccessContext:
    if not isinstance(access, AccessContext):
        raise TypeError("Platform target access must be resolved before dispatch")
    return access


@dataclass(frozen=True, slots=True)
class CatalogResult:
    project_id: UUID
    templates: tuple["PostgresOption", ...] = ()
    message: str = "No verified provisioning provider is enabled; requests are disabled"
