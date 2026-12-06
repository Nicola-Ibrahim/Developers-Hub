from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.resource_management.read_models import ResourceDetails
from hub.application.shared.dto import AccessContext, BrowserTargetAccess
from shared.mediator import Query


class ReadResource(BaseModel, Query[ResourceDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    access: AccessContext | BrowserTargetAccess
    resource_id: UUID
