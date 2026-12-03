from uuid import UUID

from pydantic import BaseModel, ConfigDict

from devops_platform.application.resource_management.read_models import ResourceDetails
from devops_platform.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.dispatch import Query


class ReadResource(BaseModel, Query[ResourceDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    resource_id: UUID
