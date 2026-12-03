"""Transport-independent values exchanged with provisioning workflows."""

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from devops_platform.domain.value_objects.access_context import AccessContext as AccessContext

if TYPE_CHECKING:
    from devops_platform.application.resource_management.catalog.models import PostgresOption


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
